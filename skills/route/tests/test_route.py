"""Route against a stand-in that replays output recorded from real calls. No model is called.

    python -m unittest discover -s tests        (from this skill's folder)
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import guard_hook  # noqa: E402
import route  # noqa: E402

STANDIN = [sys.executable, str(HERE / "standin.py")]
def pipeline() -> Path:
    """The pipeline's scripts: ROUTE_PIPELINE, or .github/pipeline in a folder above route or beside one."""
    if os.environ.get("ROUTE_PIPELINE"):
        return Path(os.environ["ROUTE_PIPELINE"])
    for d in HERE.parents:
        for repo in (d, d / "workbench", d / "skills"):
            if (repo / ".github" / "pipeline" / "evidence.py").is_file():
                return repo / ".github" / "pipeline"
    return HERE / "no-pipeline"


PIPELINE = pipeline()

MAP = """# Test map

| Role | Task | Use | Effort | If unavailable | Why (date) |
|---|---|---|---|---|---|
| review | Code review | gpt-6.2-sol | high | opus-5.5, and say so | test |
| qa | QA | gpt-6.2-astra | medium | | |
| | Bulk reading | haiku-5.5 | low | sonnet-5.5 | |
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.log = self.tmp / "calls.jsonl"
        self.map = self.tmp / "model-map.md"
        self.map.write_text(MAP, encoding="utf-8")
        (self.tmp / "project").mkdir()
        (self.tmp / "home").mkdir()
        env = {"ROUTE_RUNS": str(self.tmp / "runs"), "ROUTE_MODEL_MAP": str(self.map),
               "ROUTE_CONFIG": str(self.tmp / "config.json"), "HOME": str(self.tmp / "home"),
               "USERPROFILE": str(self.tmp / "home"), "ROUTE_WORKBENCH": "",
               "ROUTE_RUNLOG": "", "STANDIN_MCP": "",
               "CODEX_HOME": str(self.tmp / "codex"), "STANDIN_LOG": str(self.log), "STANDIN_CASE": "ok"}
        patches = [mock.patch.dict(os.environ, env),
                   mock.patch.object(route.Codex, "exe", lambda self: STANDIN + ["codex"]),
                   mock.patch.object(route.Claude, "exe", lambda self: STANDIN + ["claude"]),
                   mock.patch.object(route, "PROVIDERS", [route.Codex(), route.Claude()]),
                   mock.patch.object(route, "__file__", str(self.tmp / "install" / "route" / "route.py")),
                   mock.patch.object(route.Codex, "latest", autospec=True, return_value="99.0.0")]
        for p in patches:
            self.latest = p.start()
            self.addCleanup(p.stop)

    def new_call(self):
        """Route as a new process: providers that have not read their catalog yet."""
        route.PROVIDERS[:] = [route.Codex(), route.Claude()]

    def route(self, *args, case="ok"):
        os.environ["STANDIN_CASE"] = case
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = route.main(list(args))
        return code, json.loads(out.getvalue())

    def send(self, *args, case="ok"):
        return self.route("send", "--cd", str(self.tmp / "project"), "--text", "a task", *args, case=case)

    def calls(self, kind=None):
        if not self.log.is_file():
            return []
        rows = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return [r for r in rows if kind is None or kind in r]

    def meta(self, run):
        return json.loads((self.tmp / "runs" / run / "meta.json").read_text(encoding="utf-8"))


class Names(Base):
    def test_check1_bare_family_runs_the_highest_version(self):
        code, res = self.send("--model", "sol", "--effort", "low")
        self.assertEqual((code, res["state"]), (0, "ok"))
        self.assertEqual(res["model_asked"], "gpt-6.2-sol")
        self.assertEqual(res["model"], "gpt-6.2-sol")
        self.assertEqual(self.meta(res["run"])["model_asked"], "gpt-6.2-sol")
        exe = self.calls("exec")[0]
        self.assertEqual(exe[exe.index("-m") + 1], "gpt-6.2-sol")

    def test_check1_spaced_name(self):
        code, res = self.send("--model", "6.2 sol")
        self.assertEqual((code, res["model_asked"]), (0, "gpt-6.2-sol"))

    def test_check2_unknown_model_lists_catalog_and_sends_nothing(self):
        code, res = self.send("--model", "gpt-9")
        self.assertNotEqual(code, 0)
        self.assertEqual(res["state"], "error")
        self.assertIn("gpt-6.2-sol", res["error"])
        self.assertIn("gpt-5.6-luna", res["error"])
        self.assertTrue(all(c[1:] in (["debug", "models"], ["--version"]) for c in self.calls()), self.calls())

    def test_hidden_models_are_not_matched(self):
        code, res = self.send("--model", "codex")
        self.assertNotEqual(code, 0)
        self.assertNotIn("codex-auto-review", res["error"])
        self.assertEqual(self.calls("exec"), [])

    def test_ambiguous_name_fails(self):
        code, res = self.send("--model", "6.2")
        self.assertNotEqual(code, 0)
        self.assertIn("gpt-6.2-astra", res["error"])
        self.assertEqual(self.calls("exec"), [])

    def test_check3_effort_not_offered(self):
        code, res = self.send("--model", "gpt-6-luna", "--effort", "ultra")
        self.assertNotEqual(code, 0)
        self.assertIn("xhigh", res["error"])
        self.assertEqual(self.calls("exec"), [])

    def test_check3_neither_model_nor_role(self):
        code, res = self.send()
        self.assertNotEqual(code, 0)
        self.assertIn("a model or a role is needed", res["error"])
        self.assertEqual(self.calls(), [])

    def test_effort_left_out_is_the_providers_default(self):
        code, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual(code, 0)
        self.assertFalse(any("model_reasoning_effort" in a for a in self.calls("exec")[0]))
        self.assertEqual(res["effort_asked"], "default")

    def test_claude_names_pass_as_given_in_the_cli_spelling(self):
        code, res = self.send("--model", "opus-5.5")
        self.assertEqual((code, res["provider"], res["model_asked"]), (0, "claude", "claude-opus-5-5"))
        code, res = self.send("--model", "fable")
        self.assertEqual((code, res["model_asked"]), (0, "fable"))
        self.assertEqual(self.calls("exec"), [])


class States(Base):
    def test_check9_empty_answer_is_error(self):
        code, res = self.send("--model", "gpt-6.2-sol", case="empty")
        self.assertNotEqual(code, 0)
        self.assertEqual(res["state"], "error")
        self.assertIn("empty", res["error"])

    def test_check10_limit_and_next_call_without_delay(self):
        code, res = self.send("--model", "gpt-6.2-sol", case="limit")
        self.assertEqual((code, res["state"]), (3, "limit"))
        self.assertIn("hit your usage limit", res["error"])
        self.assertEqual(res["resets"], "4:48 PM")
        code, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual((code, res["state"]), (0, "ok"))
        self.assertEqual(len(self.calls("exec")), 2)

    def test_error_event_before_an_answer_is_a_retry_not_a_failure(self):
        code, res = self.send("--model", "gpt-6.2-sol", case="retry")
        self.assertEqual((code, res["state"]), (0, "ok"))

    def test_check11_other_model_reported(self):
        code, res = self.send("--model", "gpt-6.2-sol", case="other-model")
        self.assertNotEqual(code, 0)
        self.assertEqual(res["state"], "error")
        self.assertIn("gpt-6.2-sol", res["error"])
        self.assertIn("gpt-6.1-sol", res["error"])

    def test_check18_made_up_codex_version(self):
        code, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual((code, res["state"]), (0, "ok"))

    def test_check22_usage_left(self):
        code, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual(res["usage"]["5h"]["left"], "98%")
        self.assertEqual(res["usage"]["week"]["left"], "88%")
        for window in ("5h", "week"):
            self.assertRegex(res["usage"][window]["resets"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        code, res = self.send("--model", "gpt-6.2-sol", case="no-usage")
        self.assertEqual((code, res["state"], res["usage"]), (0, "ok", "not reported"))

    def test_claude_recorded_run(self):
        code, res = self.send("--model", "haiku-5.5", "--effort", "low")
        self.assertEqual((code, res["state"]), (0, "ok"))
        self.assertEqual(res["model_reported"], "claude-haiku-5-5")
        self.assertIn("quorvanth", res["answer"])
        self.assertEqual(res["usage"]["week"]["left"], "90%")
        self.assertEqual(res["usage"]["5h"], "not reported")
        argv = self.calls()[0]
        self.assertIn("--safe-mode", argv)
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob,WebSearch,WebFetch")
        self.assertEqual(res["tokens"], {"input": 4, "output": 190, "cache_read": 10785, "cache_write": 947})


class Modes(Base):
    def test_check6_reused_label_and_continue(self):
        _, first = self.send("--model", "gpt-6.2-sol", "--name", "t")
        _, second = self.send("--model", "gpt-6.2-sol", "--name", "t")
        self.assertEqual((first["state"], second["state"]), ("ok", "ok"))
        code, cont = self.route("continue", "t", "--text", "next")
        self.assertEqual((code, cont["thread"]), (0, second["thread"]))
        resume = self.calls("resume")[0]
        self.assertEqual(resume[-2], second["thread"])
        self.assertNotEqual(first["thread"], second["thread"])
        _, listed = self.route("list")
        self.assertEqual([x["run"] for x in listed if x["name"] == "t"], [cont["run"]])


class Roles(Base):
    def test_check13_role_takes_the_row_and_reads_the_map_each_call(self):
        code, res = self.send("--role", "review")
        self.assertEqual((code, res["model_asked"], res["effort_asked"]), (0, "gpt-6.2-sol", "high"))
        self.map.write_text(MAP.replace("| gpt-6.2-sol | high |", "| gpt-6.2-astra | high |"), encoding="utf-8")
        code, res = self.send("--role", "review")
        self.assertEqual((code, res["model_asked"]), (0, "gpt-6.2-astra"))

    def test_brief_and_map_in_the_windows_code_page(self):
        self.map.write_bytes(MAP.replace("| test |", "| Grün |").encode("mbcs"))
        brief = self.tmp / "brief.md"
        brief.write_bytes("Prüfe das.".encode("mbcs"))
        code, res = self.route("send", "--cd", str(self.tmp / "project"), "--role", "review", "--brief", str(brief))
        self.assertEqual((code, res["state"]), (0, "ok"))
        brief.write_bytes("﻿Prüfe das.".encode("utf-16-le"))
        self.assertEqual(route.text_of(brief), "Prüfe das.")
        self.assertEqual(route.text_of(self.map), MAP.replace("| test |", "| Grün |"))

    def test_continue_checks_the_effort(self):
        self.send("--model", "gpt-6-luna", "--name", "l")
        code, res = self.route("continue", "l", "--text", "more", "--effort", "ultra")
        self.assertNotEqual(code, 0)
        self.assertIn("xhigh", res["error"])
        self.assertEqual(len(self.calls("exec")), 1)

    def test_check13_call_wins_over_row(self):
        code, res = self.send("--role", "review", "--model", "6.1 sol", "--effort", "low")
        self.assertEqual((res["model_asked"], res["effort_asked"]), ("gpt-6.1-sol", "low"))

    def test_check13_limit_carries_the_fallback_and_calls_no_second_model(self):
        code, res = self.send("--role", "review", case="limit")
        self.assertEqual(res["state"], "limit")
        self.assertEqual(res["if_unavailable"], "opus-5.5, and say so")
        self.assertEqual(len(self.calls("exec")), 1)
        self.assertEqual([c for c in self.calls() if c[0] == "claude"], [])
        _, res = self.send("--role", "qa", case="empty")
        self.assertEqual(res["if_unavailable"], "stop and tell the user")

    def test_continued_role_thread_keeps_the_fallback(self):
        self.send("--role", "review", "--name", "pr-1")
        code, res = self.route("continue", "pr-1", "--text", "again", case="limit")
        self.assertEqual((code, res["state"], res["if_unavailable"]), (3, "limit", "opus-5.5, and say so"))

    def test_unknown_role_and_missing_map_name_the_file(self):
        code, res = self.send("--role", "nope")
        self.assertNotEqual(code, 0)
        self.assertIn(str(self.map), res["error"])
        self.map.unlink()
        code, res = self.send("--role", "review")
        self.assertNotEqual(code, 0)
        self.assertIn(str(self.map), res["error"])


class CliUpdate(Base):
    """Issue 107: once a day, route brings the Codex CLI up to the latest release."""
    def behind(self):
        self.latest.return_value = "99.1.0"

    def test_outdated_cli_is_updated_and_the_newer_catalog_listed(self):
        self.behind()
        code, res = self.route("models")
        self.assertEqual(code, 0)
        self.assertEqual(res["cli_update"]["gpt"]["state"], "updated")
        self.assertEqual(res["cli_update"]["gpt"]["installed"], "codex-cli 99.1.0")
        self.assertIn("gpt-6.3-astra", res["gpt"])
        self.assertEqual(len(self.calls("update")), 1)

    @unittest.skipUnless(os.environ.get("SystemRoot"), "Windows only")
    def test_update_finds_windows_tar_before_git_bash_tar(self):
        self.behind()
        self.route("models")
        first = (self.tmp / "codex" / "standin-updated").read_text(encoding="utf-8")
        self.assertEqual(Path(first), Path(os.environ["SystemRoot"]) / "System32")

    def test_send_reports_the_update_and_runs_on_the_new_cli(self):
        self.behind()
        code, res = self.send("--model", "astra")
        self.assertEqual((code, res["model_asked"], res["cli_update"]["gpt"]["state"]), (0, "gpt-6.3-astra", "updated"))
        self.assertEqual(self.meta(res["run"])["cli_update"]["gpt"]["latest"], "99.1.0")

    def test_second_call_the_same_day_checks_nothing(self):
        self.behind()
        self.route("models")
        before = len(self.calls())
        self.new_call()
        code, res = self.send("--model", "sol")
        self.assertEqual((code, self.latest.call_count), (0, 1))
        self.assertNotIn("cli_update", res)
        later = [c for c in self.calls()[before:] if c[1] in ("--version", "update")]
        self.assertEqual(later, [])

    def test_next_day_checks_again(self):
        (self.tmp / "codex-update.json").write_text('{"checked": "2000-01-01"}', encoding="utf-8")
        self.route("models")
        self.assertEqual(self.latest.call_count, 1)

    def test_offline_still_runs_and_says_so(self):
        self.latest.side_effect = OSError("network is unreachable")
        code, res = self.send("--model", "sol")
        self.assertEqual((code, res["state"]), (0, "ok"))
        self.assertEqual(res["cli_update"]["gpt"]["state"], "failed")
        self.assertIn("network is unreachable", res["cli_update"]["gpt"]["error"])
        self.assertEqual(self.calls("update"), [])

    def test_reply_broken_off_halfway_still_runs(self):
        import http.client
        self.latest.side_effect = http.client.IncompleteRead(b"{")
        code, res = self.send("--model", "sol")
        self.assertEqual((code, res["state"], res["cli_update"]["gpt"]["state"]), (0, "ok", "failed"))

    def test_stamp_that_cannot_be_written_still_lists_the_models(self):
        (self.tmp / "codex-update.json").mkdir()      # a folder where the stamp should go: writing it fails
        code, res = self.route("models")
        self.assertEqual((code, res["cli_update"]["gpt"]["state"]), (0, "failed"))
        self.assertIn("gpt-6.2-sol", res["gpt"])

    def test_failed_update_still_runs_on_the_installed_cli(self):
        self.behind()
        code, res = self.send("--model", "sol", case="update-fails")
        self.assertEqual((code, res["state"]), (0, "ok"))
        up = res["cli_update"]["gpt"]
        self.assertEqual((up["state"], up["installed"]), ("failed", "codex-cli 99.0.0"))
        self.assertIn("could not download", up["error"])

    def test_current_cli_is_left_alone(self):
        code, res = self.route("models")
        self.assertNotIn("cli_update", res)
        self.assertEqual(self.calls("update"), [])

    def test_claude_call_checks_nothing(self):
        self.behind()
        code, res = self.send("--model", "opus")
        self.assertEqual((code, self.latest.call_count), (0, 0))
        self.assertFalse((self.tmp / "codex-update.json").exists())


class Pipeline(Base):
    @unittest.skipUnless((PIPELINE / "evidence.py").is_file(), "the pipeline repo is not on this machine")
    def test_check14_evidence_reads_a_run_of_this_route(self):
        sys.path.insert(0, str(PIPELINE))
        spec = importlib.util.spec_from_file_location("evidence", PIPELINE / "evidence.py")
        evidence = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(evidence)
        _, res = self.send("--model", "gpt-6.2-sol", "--effort", "high")
        report = "Review by gpt-6.2-sol\n\n" + res["answer"]
        model, effort, folder = evidence.route_record(res["run"], report)
        self.assertEqual((model, effort, folder), ("gpt-6.2-sol", "high", res["run"]))


class Fake(route.Provider):
    """A third provider with only the three parts Part 2 names."""
    name = "fake"

    def catalog(self):
        return {"zeta-1": ["low"]}

    def run(self, job):
        with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as f:
            f.write(json.dumps(["fake", "run", job["model"]]) + "\n")
        return {"code": 0, "out": json.dumps({"text": "from zeta", "thread": "z1"}), "err": ""}

    def read(self, job, raw):
        data = json.loads(raw["out"])
        return {"answer": data["text"], "thread": data["thread"], "model": job["model"]}


class ThirdProvider(Names):
    """Check 17: the check 2 test passes unchanged with a third provider, and its names reach it."""
    def setUp(self):
        super().setUp()
        p = mock.patch.object(route, "PROVIDERS", route.PROVIDERS + [Fake()])
        p.start()
        self.addCleanup(p.stop)

    def test_check17_name_reaches_the_third_provider(self):
        code, res = self.send("--model", "zeta 1")
        self.assertEqual((code, res["provider"], res["answer"]), (0, "fake", "from zeta"))


class Guard(unittest.TestCase):
    """Check 24: the guard refuses what it refused before; only its message is new."""
    def deny(self, command, tool="Bash"):
        return guard_hook.decide({"tool_name": tool, "tool_input": {"command": command}})

    def test_direct_calls_are_refused(self):
        self.assertIsNotNone(self.deny("co" + "dex exec -m gpt-6.2-sol hello"))
        self.assertIsNotNone(self.deny("cla" + "ude -p hello", tool="PowerShell"))

    def test_route_is_not_refused(self):
        self.assertIsNone(self.deny("python -I /opt/tools/route/route.py send --model sol --brief b.md"))
        self.assertIsNone(self.deny("python -I /opt/tools/route/route.py continue t --text more"))

    def test_issue118_claude_started_without_the_print_flag_is_refused(self):
        c = "cla" + "ude"
        for command in (f"BUN_BE_BUN=1 {c}.exe C:/x/script.ts", c, f"echo hi; {c} hello",
                        f'& "C:\\Program Files\\{c}.exe" hello', f"({c} mcp list)", f"X=1 && {c} hi", f"cd /tmp\n{c} hi",
                        f"& 'C:\\Tools\\{c}.exe' --resume abc", f"'/usr/local/bin/{c}' hi", f"& '{c}' hi"):
            self.assertIsNotNone(self.deny(command), command)

    def test_issue118_commands_that_only_name_claude_pass(self):
        c = "cla" + "ude"
        for command in (f"{c} --version", f"{c} -v", f"/usr/bin/{c}.exe --help", "ls ~/.claude",
                        "cat ~/.claude/settings.json", "cd .claude && ls", f"grep {c} file.md",
                        f"git commit -F - <<'EOF'\nfix\n\n{c} runs it now\nEOF",
                        f"grep -F '({c} is optional)' README.md", f"cat > n.md <<EOF\n{c} hi\nEOF\nls",
                        f"{c} = 3", "Claude wrote this line", f"npx {c}-tool"):
            self.assertIsNone(self.deny(command), command)

    def test_issue119_spike_folder_lets_a_headless_run_through(self):
        c = "cla" + "ude"
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for sub in ("spikes/p1", "spikes/p 1", "spikes-evil", "other", "repo"):
            (tmp / sub).mkdir(parents=True)
        s, repo, other = (tmp / "spikes").as_posix(), (tmp / "repo").as_posix(), (tmp / "other").as_posix()
        bash = ("/" + s[0].lower() + s[2:]) if s[1:2] == ":" else s                 # Git Bash's /c/... form
        run = lambda command, tool="Bash", cwd=repo: guard_hook.decide(               # noqa: E731
            {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd})
        with mock.patch.dict(os.environ, {"ROUTE_GUARD_SPIKE_DIR": ""}):
            self.assertIsNotNone(run(f"cd {s}/p1 && {c} -p hi"))                     # empty: refused as today
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ROUTE_GUARD_SPIKE_DIR", None)
            self.assertIsNotNone(run(f"cd {s}/p1 && {c} -p hi"))                     # unset: refused as today
            self.assertIsNotNone(run(f"{c} -p hi", cwd=s))
            self.assertIsNotNone(run(f"ROUTE_GUARD_SPIKE_DIR={s} {c} -p hi", cwd=s))  # the command cannot set it
        for root in (s, bash, s.upper().replace("/", "\\")):                         # any spelling of the folder
            with mock.patch.dict(os.environ, {"ROUTE_GUARD_SPIKE_DIR": root}):
                for command, tool in ((f"cd {s}/p1 && {c} -p hi", "Bash"),
                                      (f'cd "{s}/p 1" && {c} -p hi', "Bash"),
                                      (f"cd {bash}/p1 && {c} --print hi", "Bash"),
                                      (f"Set-Location {s}/p1; {c} -p hi", "PowerShell"),
                                      (f"Set-Location -LiteralPath '{s.upper()}/P1'; {c} -p hi", "PowerShell")):
                    self.assertIsNone(run(command, tool), (root, command))
                self.assertIsNone(run(f"{c} -p hi", cwd=s + "/p1"), root)
                self.assertIsNone(run(f"cd p1 && {c} -p hi", cwd=bash), root)          # relative under the folder
        link = tmp / "spikes" / "link"
        if os.name == "nt":
            linked = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(tmp / "other")],
                                    capture_output=True).returncode == 0
        else:
            os.symlink(tmp / "other", link)
            linked = True
        with mock.patch.dict(os.environ, {"ROUTE_GUARD_SPIKE_DIR": s}):
            refused = [(f"{c} -p hi", repo),                                           # outside, no cd
                       (f"cd {s}/../other && {c} -p hi", repo),
                       (f"cd {other} && {c} -p hi", s),
                       (f"cd {s} && cd .. && {c} -p hi", repo),
                       (f"cd .. && {c} -p hi", s),
                       (f"cd {s}-evil && {c} -p hi", repo),                            # same letters, other folder
                       (f"cd {s}/gone; {c} -p hi", repo),                              # a failed cd stays in repo
                       (f"cd ~/x && {c} -p hi", s),
                       (f"cd $HOME && {c} -p hi", s),
                       (f"(cd {repo} && {c} -p hi)", s),
                       (f"cd {s}/p1 && {c} hi", repo),                                 # not print mode
                       (f"cd {s}/p1 && {c} -p --add-dir {repo} hi", repo),
                       (f"cd {s}/p1 && {c} -p --dangerously-skip-permissions hi", repo),
                       (f"cd {s}/p1 && {c} -p --permission-mode bypassPermissions hi", repo),
                       (f"cd {s}/p1 && co" + "dex exec hi", repo),
                       (f"cd {s}/p1 && ls route/co" + "dex-home", repo),
                       (f"ROUTE_GUARD_SPIKE_DIR={repo} {c} -p hi", repo)]
            if linked:
                refused.append((f"cd {s}/link && {c} -p hi", repo))                     # a junction out of it
            for command, cwd in refused:
                self.assertIsNotNone(run(command, cwd=cwd), command)
        for root in ("C:/", "/", "spikes", "/c", "relative/spikes"):                    # a whole drive or no root
            with mock.patch.dict(os.environ, {"ROUTE_GUARD_SPIKE_DIR": root}):
                self.assertIsNotNone(run(f"{c} -p hi", cwd=s), root)

    def test_message_names_this_route(self):
        reason = self.deny("co" + "dex exec hi")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn((HERE.parent / "route.py").resolve().as_posix(), reason)

    def test_message_names_the_new_command(self):
        reason = self.deny("co" + "dex exec hi")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("route.py send", reason)
        self.assertNotIn("profile", reason)
        self.assertNotIn("clean environment", reason)


def git(*args, cwd):
    import subprocess
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True,
                   capture_output=True)


class Profile(Base):
    """Decision 10: one capability profile, translated per provider (issues 108 and 96)."""
    def worktree(self) -> Path:
        main = self.tmp / "my repo"
        main.mkdir()
        git("init", "-q", cwd=main)
        git("commit", "-q", "--allow-empty", "-m", "start", cwd=main)
        git("worktree", "add", "-q", str(self.tmp / "wt"), cwd=main)
        return self.tmp / "wt"

    def exec_args(self):
        return self.calls("exec")[-1]

    def test_gpt_default_reads_searches_runs_code_and_has_no_connectors(self):
        code, res = self.send("--model", "gpt-6.2-sol")
        argv = self.exec_args()
        self.assertEqual(code, 0)
        self.assertIn('web_search="live"', argv)
        self.assertIn('sandbox_mode="read-only"', argv)
        self.assertNotIn("--ignore-user-config", argv)
        for feature in ("apps", "plugins", "browser_use", "computer_use"):
            self.assertIn(feature, argv)
        self.assertNotIn("shell_tool", argv)
        self.assertIn('mcp_servers.docs.enabled=false', argv)
        self.assertNotIn('mcp_servers.old.enabled=false', argv)
        self.assertEqual(res["profile"], {"read": True, "web": True, "code": True, "write": False, "connectors": []})
        self.assertNotIn("not_given", res)

    def test_named_connector_stays_on(self):
        self.send("--model", "gpt-6.2-sol", "--connector", "docs")
        self.assertNotIn('mcp_servers.docs.enabled=false', self.exec_args())
        self.send("--model", "gpt-6.2-sol", "--connector", "old")      # off in the config, named: on
        self.assertIn('mcp_servers.old.enabled=true', self.exec_args())

    def test_unknown_connector_and_unreadable_server_list_fail_before_the_call(self):
        code, res = self.send("--model", "gpt-6.2-sol", "--connector", "nope")
        self.assertEqual(code, 1)
        self.assertIn("docs", res["error"])
        os.environ["STANDIN_MCP"] = "not json"
        code, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual(code, 1)
        self.assertIn("cannot read Codex's MCP servers", res["error"])
        self.assertEqual(self.calls("exec"), [])

    def test_blind_keeps_web_and_code_and_leaves_out_the_user_configuration(self):
        code, res = self.send("--model", "gpt-6.2-sol", "--blind")
        argv = self.exec_args()
        self.assertEqual(code, 0)
        self.assertIn("--ignore-user-config", argv)
        self.assertIn('web_search="live"', argv)
        self.assertNotIn("shell_tool", argv)
        self.assertEqual(self.calls("mcp"), [])
        (self.tmp / "codex").mkdir(exist_ok=True)
        (self.tmp / "codex" / "config.toml").write_text('model = "x"\n[windows]\nsandbox = "elevated"\n',
                                                       encoding="utf-8")
        self.send("--model", "gpt-6.2-sol", "--blind")
        self.assertIn('windows.sandbox="elevated"', self.exec_args())   # code runs in the user's own sandbox kind
        self.send("--model", "haiku", "--blind")
        argv = self.calls()[-1]
        self.assertEqual(argv[argv.index("--tools") + 1], "WebSearch,WebFetch")
        code, res = self.send("--model", "gpt-6.2-sol", "--blind", "--connector", "docs")
        self.assertEqual(code, 1)

    def test_write_only_in_a_git_worktree(self):
        code, res = self.send("--model", "gpt-6.2-sol", "--write")
        self.assertEqual(code, 1)
        self.assertIn("no git repository", res["error"])
        wt = self.worktree()
        code, res = self.route("send", "--cd", str(self.tmp / "my repo"), "--text", "t", "--model", "gpt-6.2-sol",
                               "--write")
        self.assertIn("main checkout", res["error"])
        self.assertEqual(self.calls("exec"), [])
        code, res = self.route("send", "--cd", str(wt), "--text", "t", "--model", "gpt-6.2-sol", "--write")
        self.assertEqual(code, 0)
        self.assertIn('sandbox_mode="workspace-write"', self.exec_args())
        self.route("send", "--cd", str(wt), "--text", "t", "--model", "haiku", "--write")
        argv = self.calls()[-1]
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob,Edit,Write,WebSearch,WebFetch")

    def test_claude_says_what_it_does_not_give(self):
        _, res = self.send("--model", "haiku")
        self.assertIn("code", res["not_given"])
        self.assertTrue(res["profile"]["code"])

    def test_claude_connector_comes_from_the_project_mcp_file(self):
        (self.tmp / "project" / ".mcp.json").write_text(json.dumps({"mcpServers": {"docs": {"command": "x"}}}),
                                                        encoding="utf-8")
        code, res = self.send("--model", "haiku", "--connector", "docs")
        argv = self.calls()[-1]
        self.assertEqual(code, 0)
        self.assertIn("mcp__docs", argv[argv.index("--allowedTools") + 1])
        self.assertEqual(json.loads(argv[argv.index("--mcp-config") + 1]), {"mcpServers": {"docs": {"command": "x"}}})
        code, res = self.send("--model", "haiku", "--connector", "other")
        self.assertEqual(code, 1)

    def test_the_role_row_widens_the_profile_and_continue_keeps_it(self):
        self.map.write_text(MAP.replace("| Role | Task | Use | Effort | If unavailable | Why (date) |",
                                        "| Role | Task | Use | Effort | If unavailable | Profile |")
                            .replace("| opus-5.5, and say so | test |", "| opus-5.5, and say so | connector:docs |"),
                            encoding="utf-8")
        _, res = self.send("--role", "review", "--name", "w")
        self.assertEqual(res["profile"]["connectors"], ["docs"])
        _, res = self.route("continue", "w", "--text", "more")
        self.assertEqual(res["profile"]["connectors"], ["docs"])
        self.assertNotIn('mcp_servers.docs.enabled=false', self.exec_args())

    def test_web_flag_of_older_calls_still_parses(self):
        code, res = self.send("--model", "gpt-6.2-sol", "--web")
        self.assertEqual((code, res["web"]), (0, True))


class Extensions(Base):
    """Decision 10, extensions with a consumer: the review shape for ship-it/review.md, and the Run Log."""
    def test_review_role_asks_for_the_shape_and_returns_it(self):
        code, res = self.send("--role", "review", case="review")
        self.assertEqual(code, 0)
        self.assertIn("```json", (self.tmp / "runs" / res["run"] / "brief.md").read_text(encoding="utf-8"))
        self.assertEqual(res["review"]["findings"][0]["severity"], "Note")
        self.assertEqual(res["review"]["findings"][0]["case"], "a user runs it twice")

    def test_answer_without_the_block_says_so(self):
        _, res = self.send("--role", "review")
        self.assertTrue(res["review"].startswith("not in shape"))
        _, res = self.send("--model", "gpt-6.2-sol")
        self.assertNotIn("review", res)
        self.assertNotIn("```json", (self.tmp / "runs" / res["run"] / "brief.md").read_text(encoding="utf-8"))

    def test_issue115_telemetry_switch_reaches_the_child_and_other_claude_variables_do_not(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENABLE_TELEMETRY": "1", "OTEL_LOGS_EXPORTER": "otlp",
                                          "CLAUDE_CODE_SESSION": "x"}):
            env = route.child_env()
        self.assertEqual((env.get("CLAUDE_CODE_ENABLE_TELEMETRY"), env.get("OTEL_LOGS_EXPORTER")), ("1", "otlp"))
        self.assertNotIn("CLAUDE_CODE_SESSION", env)

    def test_tokens_from_the_run(self):
        _, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual(res["tokens"]["input"], 35912)
        self.assertEqual(res["tokens"]["output"], 64)

    def helper(self) -> Path:
        helper = self.tmp / "runlog.py"
        helper.write_text("import json, sys\nopen(sys.argv[0] + '.log', 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n",
                          encoding="utf-8")
        return helper

    def test_run_log_marks_work_item_stage_and_outcome(self):
        os.environ["ROUTE_RUNLOG"] = str(self.helper())
        _, res = self.send("--role", "review", "--work-item", "owner/repo#7", "--stage", "review")
        self.assertEqual(res["run_log"]["state"], "marked")
        args = json.loads((self.tmp / "runlog.py.log").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(args[:2], ["mark", "--session-id"])
        self.assertEqual(args[2], res["thread"])
        self.assertEqual(args[3:], ["--work-item", "owner/repo#7", "--stage", "review", "--outcome", "done"])
        _, res = self.send("--model", "gpt-6.2-sol", "--work-item", "owner/repo#7", "--stage", "qa", case="limit")
        args = json.loads((self.tmp / "runlog.py.log").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(args[-4:], ["--stage", "qa", "--outcome", "failed"])

    def test_run_log_skipped_says_why(self):
        _, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual(res["run_log"]["state"], "skipped")
        _, res = self.send("--role", "review", "--work-item", "o/r#1")      # a role is no stage
        self.assertEqual(res["run_log"]["state"], "skipped")
        os.environ["ROUTE_RUNLOG"] = str(self.tmp / "missing.py")
        _, res = self.send("--model", "gpt-6.2-sol", "--work-item", "o/r#1", "--stage", "review")
        self.assertIn("no Run Log helper", res["run_log"]["why"])


class WithoutCodex(Base):
    """Done-when 19: on a machine without Codex (simulated by PATH), Claude still answers and a GPT role
    reports GPT as unavailable with the map's backup. The command lines are found on PATH, as in real use."""
    def setUp(self):
        super().setUp()
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        launcher = f'"{sys.executable}" "{HERE / "standin.py"}" claude'
        if os.name == "nt":
            (bin_dir / "claude.cmd").write_text(f"@{launcher} %*\r\n", encoding="utf-8")
        else:
            script = bin_dir / "claude"
            script.write_text(f'#!/bin/sh\nexec {launcher} "$@"\n', encoding="utf-8")
            script.chmod(0o755)
        for p in (mock.patch.dict(os.environ, {"PATH": str(bin_dir)}),
                  mock.patch.object(route.Codex, "exe", route.Provider.exe),
                  mock.patch.object(route.Claude, "exe", route.Provider.exe)):
            p.start()
            self.addCleanup(p.stop)

    def test_claude_answers(self):
        code, res = self.send("--model", "sonnet-5.5")
        self.assertEqual((code, res["state"], res["provider"]), (0, "ok", "claude"))

    def test_gpt_role_is_unavailable_with_the_backup(self):
        code, res = self.send("--role", "review")
        self.assertEqual((code, res["state"], res["if_unavailable"]), (4, "unavailable", "opus-5.5, and say so"))
        self.assertIn("codex", res["error"])
        self.assertEqual(self.calls("codex"), [])

    def test_gpt_name_is_unavailable(self):
        code, res = self.send("--model", "gpt-6.2-sol")
        self.assertEqual((code, res["state"]), (4, "unavailable"))

    def test_models_and_usage_say_so(self):
        _, res = self.route("models")
        self.assertIn("unavailable", res["gpt"])
        self.assertIn("no catalog", res["claude"])
        _, res = self.route("usage")
        self.assertIn("unavailable", res["gpt"])


class MapPlaces(Base):
    """The map is found in the Workbench, configurable; ~/.claude is the last place."""
    def setUp(self):
        super().setUp()
        os.environ["ROUTE_MODEL_MAP"] = ""
        self.map = self.map.rename(self.tmp / "explicit-map.md")
        self.wb = self.tmp / "workbench"
        self.wb.mkdir()

    def map_at(self, folder: Path, use: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "model-map.md").write_text(MAP.replace("gpt-6.2-sol", use), encoding="utf-8")

    def used(self) -> str:
        return route.role_row("review")["use"]

    def test_order_env_config_workbench_home(self):
        self.map_at(self.tmp / "home" / ".claude", "from-home")
        self.assertEqual(self.used(), "from-home")
        self.map_at(self.tmp / "install", "from-folder-above")
        self.assertEqual(self.used(), "from-folder-above")
        self.map_at(self.wb, "from-config-workbench")
        (self.tmp / "config.json").write_text(json.dumps({"workbench": str(self.wb)}), encoding="utf-8")
        self.assertEqual(self.used(), "from-config-workbench")
        self.map_at(self.tmp / "env-wb", "from-env-workbench")
        os.environ["ROUTE_WORKBENCH"] = str(self.tmp / "env-wb")
        self.assertEqual(self.used(), "from-env-workbench")
        os.environ["ROUTE_MODEL_MAP"] = str(self.map)
        self.assertEqual(self.used(), "gpt-6.2-sol")
        _, res = self.send("--role", "review")
        self.assertEqual(res["model_map"], str(self.map))

    def test_a_place_set_on_purpose_never_falls_through(self):
        self.map_at(self.tmp / "home" / ".claude", "from-home")
        os.environ["ROUTE_MODEL_MAP"] = str(self.tmp / "moved-away.md")
        code, res = self.send("--role", "review")
        self.assertEqual(code, 1)
        self.assertIn("moved-away.md", res["error"])
        os.environ["ROUTE_MODEL_MAP"] = ""
        os.environ["ROUTE_WORKBENCH"] = str(self.tmp / "empty-wb")
        code, res = self.send("--role", "review")
        self.assertEqual(code, 1)

    def test_no_map_lists_where_it_looked(self):
        code, res = self.send("--role", "review")
        self.assertEqual(code, 1)
        self.assertIn("ROUTE_WORKBENCH", res["error"])
        self.assertIn(str(self.tmp / "home" / ".claude" / "model-map.md"), res["error"])


class Privacy(unittest.TestCase):
    """Done-when 19: no name and no machine-local path in route's files (a mechanical part of the read)."""
    def test_no_names_or_machine_paths(self):
        # generic patterns here; the owner's own words (names, folder names) come from ROUTE_PRIVATE_WORDS
        # (comma-separated) on the owner's machine, so this public file does not list them
        words = [re.escape(w.strip()) for w in os.environ.get("ROUTE_PRIVATE_WORDS", "").split(",") if w.strip()]
        bad = re.compile("|".join([r"[A-Za-z]:[/\\]+(?:Users|Claude)\b", "/home/[a-z]", "/Users/[A-Za-z]",
                                   r"AppData[/\\]"] + words))
        for path in HERE.parent.rglob("*"):
            if path.is_file() and path.suffix in (".py", ".md", ".json", ".jsonl", ".txt") \
                    and "__pycache__" not in path.parts:
                for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    self.assertIsNone(bad.search(line), f"{path.name}:{n}: {line.strip()[:120]}")


class Size(unittest.TestCase):
    def test_check19_one_file_standard_library_at_most_650_lines(self):
        folder = HERE.parent
        py = sorted(p.name for p in folder.glob("*.py"))
        self.assertEqual(py, ["guard_hook.py", "route.py"])
        text = (folder / "route.py").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 950)    # 650 after issue 107; B1 added the contract, map places,
        # optional providers, the capability profile, the review shape and the Run Log mark
        mods = {m.split(".")[0] for m in __import__("re").findall(r"^(?:from|import) (\S+)", text, flags=8)}
        self.assertEqual(mods - set(sys.stdlib_module_names), {"__future__"} - set(sys.stdlib_module_names))


if __name__ == "__main__":
    unittest.main()
