"""Tests for nightshift.py with fakes: no `claude` and no GitHub is reached.

    python -m unittest discover -s skills/nightshift/tests
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import nightshift as ns  # noqa: E402

A, B = "o/a", "o/b"


def body(deps="none", size="Small"):
    return f"### Intent\n\nX.\n\n### Acceptance Criteria\n\n- Y.\n\n### Size\n\n{size}\n\n### Dependencies\n\n{deps}\n"


def item(n, status="Ready", deps="none", repo=A, kind="Issue", type_="Issue", size="Small", body_=None):
    return ns.Item(id=f"I{repo}{n}", repo=repo, number=n, title=f"t{n}", body=body_ if body_ is not None
                   else body(deps, size), status=status, kind=kind, type=type_)


def closed(state="CLOSED", reason="COMPLETED"):
    return lambda repo, n: {"state": state, "stateReason": reason, "labels": []}


class Order(unittest.TestCase):
    def test_orders_by_dependencies_then_number(self):
        items = [item(1, deps="#3"), item(2), item(3, deps="o/a#2")]
        night = ns.order(items, [], {A}, closed())
        self.assertEqual([i.number for i in night.queue], [2, 3, 1])
        self.assertEqual(night.after["o/a#1"], {"o/a#3"})
        self.assertEqual(night.parked, [])

    def test_in_progress_and_open_pr_are_left_alone(self):
        items = [item(1, status="In Progress"), item(2), item(3)]
        prs = [{"number": 9, "repo": A, "closes": {"o/a#2"}}]
        night = ns.order(items, prs, {A}, closed())
        self.assertEqual([i.number for i in night.queue], [3])
        left = {r: w for r, _, w in night.left}
        self.assertIn("never started again", left["o/a#1"])
        self.assertEqual(left["o/a#2"], "open pull request o/a#9")

    def test_parks_a_dependency_not_done_and_everything_after_it(self):
        items = [item(1, deps="#5"), item(2, deps="#1"), item(3, deps="#2"), item(4), item(5, status="Backlog")]
        night = ns.order(items, [], {A}, closed())
        self.assertEqual([i.number for i in night.queue], [4])
        parked = {r: w for r, _, w in night.parked}
        self.assertEqual(parked["o/a#1"], "waits for o/a#5 (Backlog)")
        self.assertEqual(parked["o/a#2"], "depends on o/a#1, which is parked")
        self.assertEqual(parked["o/a#3"], "depends on o/a#2, which is parked")

    def test_dependency_outside_the_project(self):
        done = ns.order([item(1, deps="o/x#7")], [], {A}, closed())
        self.assertEqual([i.number for i in done.queue], [1])
        open_ = ns.order([item(1, deps="o/x#7")], [], {A}, closed("OPEN", None))
        self.assertEqual(open_.parked[0][2], "waits for o/x#7 (open, not in the Project)")
        dropped = ns.order([item(1, deps="o/x#7")], [], {A}, closed("CLOSED", "NOT_PLANNED"))
        self.assertIn("closed as not planned", dropped.parked[0][2])

    def test_done_dependency_and_cycle(self):
        night = ns.order([item(1, deps="#2"), item(2, status="Done"), item(3, deps="#4"), item(4, deps="#3")],
                         [], {A}, closed())
        self.assertEqual([i.number for i in night.queue], [1])
        self.assertEqual(sorted(r for r, _, _ in night.parked), ["o/a#3", "o/a#4"])
        self.assertTrue(all(w.startswith("dependency cycle") for _, _, w in night.parked))

    def test_repo_not_on_machine_and_not_an_issue(self):
        night = ns.order([item(1, repo=B), item(2, kind="DraftIssue")], [], {A}, closed())
        self.assertEqual(night.queue, [])
        self.assertIn("no checkout", night.parked[0][2])
        self.assertIn("not an issue", night.left[0][2])

    def test_plan_dependency_through_its_tracking_issue(self):
        plan = item(8, status="In Review", type_="Plan", body_="Tracks plans/x.md")
        night = ns.order([item(1, deps="plans/x.md"), plan], [], {A}, closed())
        self.assertEqual(night.parked[0][2], "waits for o/a#8 (In Review)")
        lost = ns.order([item(1, deps="plans/y.md")], [], {A}, closed())
        self.assertIn("cannot find the tracking issue", lost.parked[0][2])

    def test_missing_dependencies_field_is_parked(self):
        night = ns.order([item(1, body_="no header"), item(2, deps="#1")], [], {A}, closed())
        self.assertEqual(night.queue, [])
        parked = {r: w for r, _, w in night.parked}
        self.assertIn("no readable Dependencies", parked["o/a#1"])
        self.assertEqual(parked["o/a#2"], "depends on o/a#1, which is parked")

    def test_only_some_repos_keeps_the_others_as_dependencies(self):
        items = [item(1, deps="o/b#2"), item(2, repo=B, status="Done"), item(3, repo=B)]
        night = ns.order(items, [], {A, B}, closed("OPEN", None), only={A})
        self.assertEqual([i.ref for i in night.queue], ["o/a#1"])


class FakeGh:
    """The Project in memory. A session that 'merges' closes its issue."""

    def __init__(self, items):
        self.items_ = {i.ref: i for i in items}
        self.closed, self.labels, self.comments, self.prs, self.calls = set(), {}, [], [], []

    def items(self):
        return [ns.Item(**vars(i)) for i in self.items_.values()]

    def open_prs(self, repo):
        return [p for p in self.prs if p["repo"] == repo]

    def issue(self, repo, n):
        ref = f"{repo}#{n}"
        return {"state": "CLOSED" if ref in self.closed else "OPEN",
                "stateReason": "COMPLETED" if ref in self.closed else None,
                "labels": [{"name": x} for x in sorted(self.labels.get(ref, ()))]}

    def set_status(self, it, status):
        self.calls.append(("status", it.ref, status))
        self.items_[it.ref].status = status

    def label(self, it, name):
        self.labels.setdefault(it.ref, set()).add(name)

    def comment(self, it, text):
        self.comments.append((it.ref, text))


class Handle:
    def __init__(self, polls, code, on_end):
        self.polls, self.code, self.on_end = polls, code, on_end

    def poll(self):
        self.polls -= 1
        if self.polls > 0:
            return None
        self.on_end()
        return self.code


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.row = {"role": "build-small", "model": "m", "effort": "medium"}
        self._row, ns.row = ns.row, lambda role: dict(self.row, role=role)
        self._mark, ns.mark = ns.mark, lambda *a: ""

    def tearDown(self):
        ns.row, ns.mark = self._row, self._mark
        self.tmp.cleanup()

    def night(self, items, outcomes, parallel=1, polls=3, log_text=None):
        gh = FakeGh(items)
        night = ns.order(gh.items(), [], {A}, gh.issue)
        live, self.started = [0], []
        self.peak_seen = 0

        def launch(argv, cwd, log):
            n = int(log.stem.rsplit("-", 1)[1])
            ref = f"{A}#{n}"
            self.started.append((n, argv))
            self.assertEqual(gh.items_[ref].status, "In Progress", "claimed before the start")
            for d in night.after.get(ref, ()):
                self.assertEqual(gh.items_[d].status, "Done", f"{ref} started before {d} merged")
            live[0] += 1
            self.peak_seen = max(self.peak_seen, live[0])
            if log_text:
                log.write_text(log_text, encoding="utf-8")

            def end():
                live[0] -= 1
                if outcomes.get(n) == "merged":
                    gh.closed.add(ref)
                    gh.items_[ref].status = "Done"
                elif outcomes.get(n) == "needs-you":
                    gh.labels.setdefault(ref, set()).add("needs-you")
            return Handle(polls + n % 2, 0, end)

        runner = ns.Runner(gh, night, {A: "."}, self.folder, parallel, launch=launch, wait=0)
        runner.run(lambda: None)
        return gh, night, runner

    def test_concurrency_limit_holds(self):
        items = [item(n) for n in range(1, 6)]
        _, night, runner = self.night(items, {n: "merged" for n in range(1, 6)}, parallel=2)
        self.assertEqual(self.peak_seen, 2)
        self.assertEqual(runner.peak, 2)
        self.assertEqual(len(night.merged), 5)

    def test_sequential_by_default_and_dependency_waits_for_merge(self):
        items = [item(1, deps="#2"), item(2), item(3)]
        _, night, _ = self.night(items, {1: "merged", 2: "merged", 3: "merged"}, parallel=3, polls=4)
        order = [n for n, _ in self.started]
        self.assertLess(order.index(2), order.index(1))
        self.assertEqual(sorted(r for r, _ in night.merged), ["o/a#1", "o/a#2", "o/a#3"])

    def test_parked_item_parks_its_dependents(self):
        items = [item(1), item(2, deps="#1"), item(3)]
        gh, night, _ = self.night(items, {1: "fail", 3: "merged"})
        parked = {r: w for r, _, w in night.parked}
        self.assertIn("without a merge", parked["o/a#1"])
        self.assertEqual(parked["o/a#2"], "depends on o/a#1, which is parked")
        self.assertNotIn(2, [n for n, _ in self.started])
        self.assertIn("needs-you", gh.labels["o/a#1"])
        self.assertEqual([r for r, _ in night.merged], ["o/a#3"])

    def test_ship_it_parked_itself(self):
        gh, night, _ = self.night([item(1)], {1: "needs-you"})
        self.assertEqual(night.parked[0][2], "ship-it parked it; its reason is on the issue")
        self.assertEqual(gh.comments, [], "nightshift adds no second comment")

    def test_never_starts_an_item_in_progress_or_claimed_since_the_plan(self):
        items = [item(1), item(2)]
        gh = FakeGh(items)
        night = ns.order(gh.items(), [], {A}, gh.issue)
        gh.items_["o/a#2"].status = "In Progress"       # a second night, or the owner, took it meanwhile
        gh.prs.append({"number": 7, "repo": A, "closes": {"o/a#1"}})
        started = []
        runner = ns.Runner(gh, night, {A: "."}, self.folder, 2, launch=lambda *a: started.append(a), wait=0)
        runner.run(lambda: None)
        self.assertEqual(started, [])
        left = {r: w for r, _, w in night.left}
        self.assertEqual(left["o/a#1"], "not started: open pull request o/a#7")
        self.assertEqual(left["o/a#2"], "not started: no longer Ready (In Progress)")

    def test_usage_limit_stops_new_starts(self):
        items = [item(1), item(2)]
        _, night, runner = self.night(items, {}, log_text="You've hit your limit, resets 3am")
        self.assertEqual([n for n, _ in self.started], [1])
        self.assertEqual(runner.stop, "a session hit a usage limit")
        self.assertEqual(dict((r, w) for r, _, w in night.parked)["o/a#2"],
                         "not started: a session hit a usage limit")

    def test_role_follows_size(self):
        seen = []
        ns.row = lambda role: seen.append(role) or dict(self.row, role=role)
        self.night([item(1, size="Large"), item(2)], {1: "merged", 2: "merged"})
        self.assertEqual(seen, ["build-large", "build-small"])


class Guards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self._row, ns.row = ns.row, lambda role: {"role": role, "model": "m", "effort": "medium"}
        self._mark, ns.mark = ns.mark, lambda *a: ""

    def tearDown(self):
        ns.row, ns.mark = self._row, self._mark
        self.tmp.cleanup()

    def test_a_session_that_cannot_start_is_parked_and_the_night_goes_on(self):
        gh = FakeGh([item(1), item(2)])
        night = ns.order(gh.items(), [], {A}, gh.issue)
        started = []

        def launch(argv, cwd, log):
            if log.stem.endswith("-1"):
                raise OSError("checkout moved")
            started.append(cwd)
            gh.closed.add("o/a#2")
            return Handle(1, 0, lambda: None)
        ns.Runner(gh, night, {A: "C:/checkout"}, self.folder, 1, launch=launch, wait=0).run(lambda: None)
        parked = {r: w for r, _, w in night.parked}
        self.assertIn("its session did not start: checkout moved", parked["o/a#1"])
        self.assertIn("needs-you", gh.labels["o/a#1"])
        self.assertEqual([r for r, _ in night.merged], ["o/a#2"])
        self.assertNotEqual(Path(started[0]).resolve(), Path("C:/checkout").resolve(),
                            "a session starts outside the live checkout")

    def test_claim_sees_a_pull_request_in_the_other_repo(self):
        gh = FakeGh([item(1)])
        night = ns.order(gh.items(), [], {A, B}, gh.issue)
        gh.prs.append({"number": 4, "repo": B, "closes": {"o/a#1"}})
        ns.Runner(gh, night, {A: ".", B: "."}, self.folder, 1, launch=lambda *a: 1 / 0, wait=0).run(lambda: None)
        self.assertEqual(night.left[0][2], "not started: open pull request o/b#4")

    def test_route_lock_left_by_a_session_is_freed(self):
        gh = FakeGh([item(1), item(2)])
        night = ns.order(gh.items(), [], {A}, gh.issue)
        lock = self.folder / "route.lock"

        def launch(argv, cwd, log):
            n = log.stem.rsplit("-", 1)[1]
            if n == "1":
                lock.write_text("o/a#1", encoding="utf-8")
            else:
                self.assertFalse(lock.exists(), "the lock of a finished session is gone")
            return Handle(1, 0, lambda: None)
        ns.Runner(gh, night, {A: "."}, self.folder, 1, launch=launch, wait=0).run(lambda: None)
        self.assertFalse(lock.exists())

    def test_running_items_are_in_the_report(self):
        gh = FakeGh([item(1)])
        night = ns.order(gh.items(), [], {A}, gh.issue)
        seen = []
        runner = ns.Runner(gh, night, {A: "."}, self.folder, 1, launch=lambda *a: Handle(2, 0, lambda: None), wait=0)
        runner.run(lambda: seen.append(ns.render(night, [], [], runner, dry=False)))
        self.assertIn("## Running now (claimed, In Progress)\n\n- o/a#1", seen[0])
        self.assertNotIn("Running now", seen[-1])

    def test_title_mention_counts_as_open_pull_request(self):
        class G(ns.GitHub):
            def _run(self, args):
                return json.dumps([{"number": 5, "title": "Fix the export (#18)", "body": "", "headRefName": "x",
                                    "closingIssuesReferences": []}])
        self.assertEqual(G({})._run([]) and G({}).open_prs(A)[0]["closes"], {"o/a#18"})

    def test_one_night_at_a_time(self):
        lock = self.folder / "running.lock"
        self.assertEqual(ns.take_night(lock), "")
        self.assertIn("another night is running", ns.take_night(lock))
        lock.write_text("999999", encoding="utf-8")      # a night that broke off: no such process
        self.assertEqual(ns.take_night(lock), "")
        self.assertEqual(lock.read_text(), str(os.getpid()))


class Absent(unittest.TestCase):
    """The Presence Flag reaches every session: checked on what a fake `claude` really received."""

    def test_flags_and_environment_reach_the_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fake = tmp / "fake_claude.py"
            fake.write_text(textwrap.dedent("""
                import json, os, sys
                json.dump({"argv": sys.argv[1:], "presence": os.environ.get("WORKBENCH_PRESENCE"),
                           "claudecode": os.environ.get("CLAUDECODE")},
                          open(os.environ["FAKE_OUT"], "w"))
            """), encoding="utf-8")
            os.environ.update(NIGHTSHIFT_CLAUDE=json.dumps([sys.executable, str(fake)]), FAKE_OUT=str(tmp / "out.json"), CLAUDECODE="1")
            try:
                argv = ns.session_argv("do it", {"model": "m", "effort": "medium"}, "sid-1")
                h = ns.start(argv, str(tmp), tmp / "s.log")
                self.assertEqual(h.wait(), 0, (tmp / "s.log").read_text())
                h.log_file.close()
            finally:
                for k in ("NIGHTSHIFT_CLAUDE", "FAKE_OUT", "CLAUDECODE"):
                    os.environ.pop(k, None)
            got = json.loads((tmp / "out.json").read_text())
        a = got["argv"]
        self.assertEqual(got["presence"], "absent")
        self.assertIsNone(got["claudecode"], "a session started from inside Claude Code starts clean")
        self.assertEqual(json.loads(a[a.index("--settings") + 1]), {"outputStyle": "default"})
        self.assertEqual(a[a.index("--disallowedTools") + 1], "AskUserQuestion")
        self.assertIn("TODO(human)", a[a.index("--append-system-prompt") + 1])
        self.assertEqual(a[a.index("-p") + 1], "do it")
        self.assertEqual((a[a.index("--model") + 1], a[a.index("--effort") + 1]), ("m", "medium"))
        self.assertEqual(a[a.index("--session-id") + 1], "sid-1")


class Homes(unittest.TestCase):
    """nightshift reads the Project's ids and the roles from their one homes, never from a copy."""

    def test_states_md_ids(self):
        ids = ns.project_ids(ns.STATES.read_text(encoding="utf-8"))
        self.assertEqual(set(ids["options"]), set(ns.STATUS_NAMES))
        with self.assertRaises(ns.Failed):
            ns.project_ids("no ids here")

    def test_model_map_rows(self):
        r = ns.row("build-large")
        self.assertTrue(r["model"].startswith("claude-"))
        self.assertTrue(r["effort"])

    def test_dry_run_starts_nothing(self):
        """plan with fakes for gh and claude: prints the night, starts no session, writes nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            items = {"items": [{"id": "X1", "status": "Ready", "item type": "Issue",
                                "content": {"repository": A, "number": "1", "title": "one", "body": body(),
                                            "type": "Issue"}}]}
            fake_gh = tmp / "fake_gh.py"
            fake_gh.write_text(textwrap.dedent(f"""
                import json, sys
                a = sys.argv[1:]
                if a[:2] == ["project", "item-list"]:
                    print(json.dumps({json.dumps(items)}))
                elif a[:2] == ["pr", "list"]:
                    print("[]")
                else:
                    open(r"{tmp / 'wrote.txt'}", "a").write(" ".join(a) + "\\n"); print("{{}}")
            """), encoding="utf-8")
            cfg = tmp / "cfg.json"
            cfg.write_text(json.dumps({"repos": [{"slug": A, "path": str(tmp)}]}), encoding="utf-8")
            fake_sweep = tmp / "fake_sweep.py"
            fake_sweep.write_text("import sys; print('- left: C:/t/x (x): no PR', ' '.join(sys.argv[1:]))", encoding="utf-8")
            env = dict(os.environ, NIGHTSHIFT_GH=json.dumps([sys.executable, str(fake_gh)]), NIGHTSHIFT_CLAUDE=str(tmp / "no-such-claude"),
                       NIGHTSHIFT_SWEEP=json.dumps([sys.executable, str(fake_sweep)]))
            p = subprocess.run([sys.executable, str(HERE.parent / "nightshift.py"), "plan", "--config", str(cfg),
                                "--dir", str(tmp / "night")], capture_output=True, text=True, env=env,
                               encoding="utf-8")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("- o/a#1 one (Small)", p.stdout)
            self.assertIn("would run Triage in write mode", p.stdout)
            self.assertIn("WORKBENCH_PRESENCE=absent", p.stdout)
            self.assertFalse((tmp / "wrote.txt").exists(), "a dry run writes nothing on GitHub")
            self.assertFalse((tmp / "night").exists(), "a dry run writes no night folder")
            self.assertIn("## Worktrees (dry run, nothing removed)", p.stdout)
            self.assertIn(f"- left: C:/t/x (x): no PR sweep --repo {A}", p.stdout, "a plan sweeps without --write")

    def test_a_project_that_cannot_be_read_still_reports_the_sweep(self):
        class G:
            def items(self):
                raise ns.Failed("HTTP 502")
        with tempfile.TemporaryDirectory() as tmp:
            a = type("A", (), {"config": "c", "no_triage": True, "repo": None, "parallel": 1})()
            with mock.patch.object(ns, "sweep_worktrees", lambda *x, **k: ["- removed: C:/t/done (done): merged PR #1"]), \
                    mock.patch("builtins.print"):
                self.assertEqual(ns.night_of(a, G(), {}, Path(tmp) / "night", ["- started"], dry=False), 1)
            report = (Path(tmp) / "night" / "report.md").read_text(encoding="utf-8")
            self.assertIn("- removed: C:/t/done (done): merged PR #1", report)
            self.assertIn("cannot read the Project: HTTP 502", report)

    def test_sweep_lines_for_the_report(self):
        """A run sweeps with --write and only tonight's repos; a sweep that fails is a line, never a stop."""
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.py"
            fake.write_text("import os, sys; print('- removed: x', ' '.join(sys.argv[1:]), "
                            "os.environ['SKILL_PIPELINE_CONFIG'])", encoding="utf-8")
            with mock.patch.dict(os.environ, NIGHTSHIFT_SWEEP=json.dumps([sys.executable, str(fake)])):
                self.assertEqual(ns.sweep_worktrees("cfg.json", ["o/a", "o/b"], write=True),
                                 [f"- removed: x sweep --write --repo o/a --repo o/b {Path('cfg.json').resolve()}"],
                                 "a relative config is passed on as an absolute path")
            fake.write_text("import sys; print('- left: y'); sys.exit('boom')", encoding="utf-8")
            with mock.patch.dict(os.environ, NIGHTSHIFT_SWEEP=json.dumps([sys.executable, str(fake)])):
                self.assertEqual(ns.sweep_worktrees("c", [], write=False),
                                 ["- left: y", "- the sweep failed (code 1): boom"])
            with mock.patch.dict(os.environ, NIGHTSHIFT_SWEEP=str(Path(tmp) / "no-such-program")):
                self.assertIn("the sweep did not run", ns.sweep_worktrees("c", [], write=False)[0])


if __name__ == "__main__":
    unittest.main()
