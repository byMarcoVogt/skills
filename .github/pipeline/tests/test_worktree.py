"""worktree.py against real git repos in a temporary folder; only GitHub is faked.
Run: python -m unittest discover -s .github/pipeline/tests"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import worktree  # noqa: E402

REAL_PULLS = worktree.pulls

SLUG = "me/repo"
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


def git(*args, cwd) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True, env=ENV,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()


def pr(number, branch, sha, state="closed", merged=True, repo=SLUG):
    return {"number": number, "state": state, "merged_at": "2026-12-14T00:00:00Z" if merged else None,
            "head": {"ref": branch, "sha": sha, "repo": {"full_name": repo} if repo else None},
            "base": {"ref": "main"}}


class Sweep(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(self._clean)
        origin, self.live, self.folder = self.tmp / "origin.git", self.tmp / "live", self.tmp / "trees"
        git("init", "-q", "--bare", "-b", "main", str(origin), cwd=self.tmp)
        git("clone", "-q", str(origin), str(self.live), cwd=self.tmp)
        git("checkout", "-q", "-b", "main", cwd=self.live)
        (self.live / ".gitignore").write_text("*.log\n__pycache__/\n", encoding="utf-8")
        (self.live / "a.txt").write_text("a\n", encoding="utf-8")
        git("add", "-A", cwd=self.live)
        git("commit", "-q", "-m", "start", cwd=self.live)
        git("push", "-q", "origin", "main", cwd=self.live)
        self.prs = {}           # branch -> list of pull requests, or an Exception to raise
        cfg = {"worktrees": str(self.folder), "repos": [{"slug": SLUG, "path": str(self.live)}]}
        for patch in (mock.patch.object(worktree, "config", lambda: cfg),
                      mock.patch.object(worktree, "repo_entry", lambda key: cfg["repos"][0]),
                      mock.patch.object(worktree, "pulls", self._pulls)):
            patch.start()
            self.addCleanup(patch.stop)

    def _clean(self):
        os.chdir(Path(__file__).resolve().parent)
        subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(self.tmp)] if os.name == "nt" else ["rm", "-rf", str(self.tmp)],
                       capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _pulls(self, slug, branch):
        got = self.prs.get(branch, [])
        if isinstance(got, Exception):
            raise got
        return got

    def tree(self, branch, commit=True, where=None) -> tuple[Path, str]:
        """A worktree with its own branch from main; with commit, one commit on it. Returns path and tip."""
        path = where or self.folder / "repo" / branch
        git("worktree", "add", "-q", "-b", branch, str(path), "main", cwd=self.live)
        if commit:
            (path / f"{branch.replace('/', '-')}.txt").write_text(branch, encoding="utf-8")
            git("add", "-A", cwd=path)
            git("commit", "-q", "-m", branch, cwd=path)
        return path, git("rev-parse", "HEAD", cwd=path)

    def merged(self, branch, **kw) -> tuple[Path, str]:
        path, sha = self.tree(branch, **kw)
        self.prs[branch] = [pr(1, branch, sha)]
        return path, sha

    def lines(self, write=False) -> str:
        return "\n".join(worktree.sweep(write))

    def branch_exists(self, branch) -> bool:
        return bool(git("branch", "--list", branch, cwd=self.live))

    # ---------------------------------------------------------------- removal rules

    def test_merged_clean_matching_tip_is_removed_with_its_branch(self):
        path, _ = self.merged("done")
        self.assertIn("would remove:", self.lines())
        self.assertTrue(path.exists(), "a dry run removes nothing")
        out = self.lines(write=True)
        self.assertIn("- removed: ", out)
        self.assertIn("merged PR #1", out)
        self.assertFalse(path.exists())
        self.assertFalse(self.branch_exists("done"))

    def test_pycache_does_not_count_as_a_change(self):
        path, _ = self.merged("cache")
        (path / "__pycache__").mkdir()
        (path / "__pycache__" / "x.pyc").write_bytes(b"\0")
        (path / "sub" / "__pycache__").mkdir(parents=True)
        (path / "sub" / "__pycache__" / "y.pyc").write_bytes(b"\0")
        self.assertIn("- removed: ", self.lines(write=True))
        self.assertFalse(path.exists())

    def test_a_tracked_file_in_pycache_counts_as_a_change(self):
        path, _ = self.tree("tracked-cache")
        (path / "__pycache__").mkdir()
        (path / "__pycache__" / "kept.txt").write_text("v1", encoding="utf-8")
        git("add", "-f", "-A", cwd=path)
        git("commit", "-q", "-m", "tracked cache", cwd=path)
        self.prs["tracked-cache"] = [pr(1, "tracked-cache", git("rev-parse", "HEAD", cwd=path))]
        (path / "__pycache__" / "kept.txt").write_text("v2", encoding="utf-8")
        self.assertIn("(tracked-cache): merged PR #1, but changed: 1 file(s)", self.lines(write=True))
        self.assertEqual((path / "__pycache__" / "kept.txt").read_text(encoding="utf-8"), "v2")

    def test_a_clean_tracked_file_in_pycache_survives_the_removal_attempt(self):
        path, _ = self.tree("fixture")
        (path / "__pycache__").mkdir()
        (path / "__pycache__" / "fixture.txt").write_text("keep", encoding="utf-8")
        (path / "__pycache__" / "x.pyc").write_bytes(b"\0")
        git("add", "-f", "__pycache__/fixture.txt", cwd=path)
        git("commit", "-q", "-m", "fixture", cwd=path)
        self.prs["fixture"] = [pr(1, "fixture", git("rev-parse", "HEAD", cwd=path))]
        self.assertIn("- removed: ", self.lines(write=True), "only the untracked .pyc was in the way")
        self.assertFalse(path.exists())

    def test_a_swept_slash_branch_leaves_no_empty_folder(self):
        path, _ = self.merged("release/1.2", where=self.folder / "repo" / "release" / "1.2")
        self.assertIn("- removed: ", self.lines(write=True))
        self.assertFalse((self.folder / "repo" / "release").exists())
        self.assertTrue((self.folder / "repo").exists(), "the repo's folder stays")
        self.assertEqual(worktree.new("repo", "release"), self.folder / "repo" / "release")

    def test_changes_keep_it(self):
        cases = {"tracked": lambda p: (p / "a.txt").write_text("changed", encoding="utf-8"),
                 "untracked": lambda p: (p / "new.txt").write_text("x", encoding="utf-8"),
                 "ignored": lambda p: (p / "notes.log").write_text("x", encoding="utf-8")}
        for name, change in cases.items():
            path, _ = self.merged(name)
            change(path)
        out = self.lines(write=True)
        for name in cases:
            self.assertIn(f"({name}): merged PR #1, but changed: 1 file(s)", out)
            self.assertTrue((self.folder / "repo" / name).exists(), name)
            self.assertTrue(self.branch_exists(name), name)

    def test_tip_not_the_pull_requests_head_keeps_it(self):
        path, sha = self.tree("moved")
        self.prs["moved"] = [pr(1, "moved", "0" * 40)]
        self.assertIn("but the local tip", self.lines(write=True))
        self.assertTrue(path.exists())

    def test_tip_and_files_are_read_again_right_before_removal(self):
        path, sha = self.merged("late")
        t = next(t for t in worktree.trees(self.live) if t.branch == "late")
        (path / "late.txt").write_text("changed after judging", encoding="utf-8")
        self.assertIn("changed since", worktree.remove(t, self.live, pr(1, "late", sha)))
        git("checkout", "-q", "--", ".", cwd=path)
        (path / "more.txt").write_text("x", encoding="utf-8")
        git("add", "-A", cwd=path)
        git("commit", "-q", "-m", "more", cwd=path)
        self.assertIn("tip moved", worktree.remove(t, self.live, pr(1, "late", sha)))
        self.assertTrue(path.exists())
        self.assertTrue(self.branch_exists("late"))

    def test_the_shell_standing_in_it_keeps_it(self):
        path, _ = self.merged("here")
        os.chdir(path)
        out = self.lines(write=True)
        self.assertIn("left: ", out)
        self.assertIn("the shell stands in it", out)
        self.assertTrue(path.exists())
        self.assertTrue(self.branch_exists("here"))

    @unittest.skipUnless(os.name == "nt", "a held folder is a Windows lock")
    def test_a_folder_another_process_holds_is_left(self):
        path, _ = self.merged("held")
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], cwd=path,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        out = self.lines(write=True)
        self.assertIn("another process holds the folder", out)
        self.assertTrue(path.exists())
        self.assertTrue(self.branch_exists("held"))

    def test_a_fork_with_the_same_branch_name_is_not_this_repos_pull_request(self):
        got = {"head": {"ref": "x", "repo": {"full_name": "someone/repo"}}, "base": {"ref": "main"}}
        mine = {"head": {"ref": "x", "repo": {"full_name": "me/repo"}}, "base": {"ref": "main"}}
        gone = {"head": {"ref": "x", "repo": None}, "base": {"ref": "main"}}
        other_base = {"head": {"ref": "x", "repo": {"full_name": "me/repo"}}, "base": {"ref": "dev"}}
        with mock.patch.object(worktree, "api", lambda path: [got, mine, gone, other_base]):
            self.assertEqual(REAL_PULLS(SLUG, "x"), [mine])

    def test_a_repo_github_does_not_show_is_unknown_not_no_pr(self):
        """gh gives None for a 404, e.g. when the token lost access to a private repo."""
        self.tree("hidden")
        with mock.patch.object(worktree, "pulls", REAL_PULLS), mock.patch.object(worktree, "api", lambda path: None):
            out = self.lines(write=True)
        self.assertIn("(hidden): unknown: GitHub could not be asked", out)

    def test_a_removal_git_refuses_keeps_the_branch(self):
        path, _ = self.merged("refused")
        real = worktree.run

        def run(args, cwd=None, check=True, stdin=None):
            if args[1:3] == ["worktree", "remove"]:
                raise worktree.Failed("git worktree remove ...: Permission denied")
            return real(args, cwd=cwd, check=check, stdin=stdin)

        with mock.patch.object(worktree, "run", run):
            out = self.lines(write=True)
        self.assertIn("could not be removed", out)
        self.assertTrue(path.exists())
        self.assertTrue(self.branch_exists("refused"))

    # ---------------------------------------------------------------- listed, never touched

    def test_every_other_case_is_listed_and_left(self):
        self.tree("open")
        self.prs["open"] = [pr(2, "open", "1" * 40, state="open", merged=False)]
        self.tree("closed")
        self.prs["closed"] = [pr(3, "closed", "1" * 40, merged=False)]
        self.tree("nopr")
        self.tree("onmain", commit=False)
        self.tree("unknown")
        self.prs["unknown"] = worktree.Failed("gh api ...: HTTP 502")
        self.merged("outside", where=self.tmp / "elsewhere" / "outside")
        self.merged("app", where=self.tmp / "x" / ".claude" / "worktrees" / "app")
        self.merged("codex", where=self.tmp / ".codex" / "worktrees" / "codex")
        out = self.lines(write=True)
        for want in ("(open): open PR #2", "(closed): closed unmerged PR #3", "(nopr): no PR",
                     "(onmain): no PR, already on main", "(unknown): unknown: GitHub could not be asked",
                     "(outside): outside the worktrees folder", "(app): made by the Claude app",
                     "(codex): made by Codex"):
            self.assertIn(want, out)
        self.assertNotIn("(nopr): no PR, already on main", out)
        self.assertNotIn("removed", out)
        self.assertEqual(out.count("- left: "), 8)
        for branch in ("open", "closed", "nopr", "onmain", "unknown", "outside", "app", "codex"):
            self.assertTrue(self.branch_exists(branch), branch)

    def test_a_listed_worktree_shows_its_changes(self):
        path, _ = self.tree("draft")
        (path / "wip.txt").write_text("x", encoding="utf-8")
        self.assertIn("(draft): no PR, 1 changed file(s)", self.lines())

    def test_open_pull_request_wins_over_an_earlier_merged_one(self):
        path, sha = self.tree("again")
        self.prs["again"] = [pr(1, "again", sha), pr(4, "again", sha, state="open", merged=False)]
        self.assertIn("(again): open PR #4", self.lines(write=True))
        self.assertTrue(path.exists())

    def test_the_live_copy_itself_is_never_listed(self):
        self.assertEqual(worktree.trees(self.live), [])
        self.assertEqual(self.lines(), "")

    # ---------------------------------------------------------------- new

    def test_new_makes_the_worktree_from_fresh_origin_main(self):
        other = self.tmp / "other"
        git("clone", "-q", str(self.tmp / "origin.git"), str(other), cwd=self.tmp)
        (other / "b.txt").write_text("b", encoding="utf-8")
        git("add", "-A", cwd=other)
        git("commit", "-q", "-m", "newer main", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)
        newest = git("rev-parse", "HEAD", cwd=other)
        path = worktree.new("repo", "feat/thing")
        self.assertEqual(path, self.folder / "repo" / "feat" / "thing")
        self.assertEqual(git("rev-parse", "HEAD", cwd=path), newest, "made from origin/main as fetched now")
        self.assertEqual(git("branch", "--show-current", cwd=path), "feat/thing")
        with self.assertRaises(worktree.Failed):
            worktree.new("repo", "feat/thing")


if __name__ == "__main__":
    unittest.main()
