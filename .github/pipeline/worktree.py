"""Make worktrees in one place, and clean up the finished ones.

    python worktree.py new <repo> <branch>     make <worktrees>/<repo-name>/<branch> from freshly fetched origin/main
                                               and print its path
    python worktree.py sweep                   list every worktree of the pipeline repos and what a sweep would do
    python worktree.py sweep --write           remove the finished ones, list the rest

<worktrees> is the worktrees folder of the pipeline config. A slash in the branch makes a subfolder.

The sweep removes a worktree, and force-deletes its local branch, only when all of these hold:
  - it lies under the configured worktrees folder and belongs to a pipeline repo
  - GitHub has a merged pull request from its branch into main, opened from the same repo
  - the local tip is that pull request's head commit
  - it holds no change but __pycache__ (ignored files counted)
Right before the removal it reads the tip and the files again. It removes with `git worktree remove` (no force),
and deletes the branch only once that worked and only while it still points at the pull request's head. A worktree the shell stands in, or a folder another process
holds, is reported and left.

Everything else is listed and never touched: an open pull request, a closed unmerged one, no pull request
(marked "already on main" when its tip is in origin/main), changes, a path outside the worktrees folder, a
worktree another tool made (the Claude app's .claude/worktrees/, Codex), and any case where GitHub could not
be asked (unknown).
"""
import argparse
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from common import Failed, api, config, main, repo_entry, run

TOOLS = (("/.claude/worktrees/", "made by the Claude app"), ("/.codex/worktrees/", "made by Codex"))


@dataclass
class Tree:
    path: Path
    head: str = ""
    branch: str | None = None       # None: detached
    locked: bool = False
    prunable: bool = False


def norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def under(child, parent) -> bool:
    c, p = norm(child), norm(parent).rstrip("\\/")
    return c == p or c.startswith(p + os.sep)


def trees(live: Path) -> list[Tree]:
    """The repo's worktrees from `git worktree list --porcelain`, without the live copy itself."""
    out, cur = [], None
    for line in run(["git", "worktree", "list", "--porcelain"], cwd=live).splitlines() + [""]:
        key, _, value = line.partition(" ")
        if not line:
            if cur:
                out.append(cur)
            cur = None
        elif key == "worktree":
            cur = Tree(Path(value))
        elif cur is None:
            continue
        elif key == "HEAD":
            cur.head = value
        elif key == "branch":
            cur.branch = value.removeprefix("refs/heads/")
        elif key == "locked":
            cur.locked = True
        elif key == "prunable":
            cur.prunable = True
    return [t for t in out if norm(t.path) != norm(live)]


def status(tree: Path) -> tuple[list[str], list[str]]:
    """(changes, caches): every path `git status` shows, ignored and untracked files included, split into the
    untracked or ignored files in __pycache__ (caches) and all the rest (changes). A tracked file always counts."""
    parts = run(["git", "status", "--porcelain", "-z", "--ignored", "--untracked-files=all"], cwd=tree).split("\0")
    left, caches, i = [], [], 0
    while i < len(parts):
        entry, i = parts[i], i + 1
        if not entry:
            continue
        if entry[0] in "RC":
            i += 1          # a rename or copy: its original path follows
        path = entry[3:]
        if entry[:2] in ("??", "!!") and "__pycache__" in Path(path).parts:
            caches.append(path)
        else:
            left.append(path)
    return left, caches


def changes(tree: Path) -> list[str]:
    return status(tree)[0]


def pulls(slug: str, branch: str) -> list[dict]:
    """The pull requests from this branch of this repo into main, any state. A fork's are left out."""
    owner = slug.split("/")[0]
    got = api(f"repos/{slug}/pulls?state=all&base=main&head={owner}:{quote(branch, safe='/')}&per_page=100")
    if not isinstance(got, list):       # a 404: the repo cannot be seen, which says nothing about the branch
        raise Failed(f"GitHub did not show the pull requests of {slug} (no access?)")
    return [p for p in got if p["head"]["ref"] == branch and p["base"]["ref"] == "main"
            and (p["head"].get("repo") or {}).get("full_name", "").lower() == slug.lower()]


def on_main(tree: Tree, live: Path) -> bool:
    try:
        run(["git", "merge-base", "--is-ancestor", tree.head, "origin/main"], cwd=live)
        return True
    except Failed:
        return False


def judge(t: Tree, slug: str, folder: Path, live: Path) -> tuple[str, str, dict | None]:
    """('remove', why, the merged pull request) or ('leave', why, None)."""
    where = t.path.as_posix().lower() + "/"
    for mark, who in TOOLS:
        if mark in where:
            return "leave", who, None
    if not under(t.path, folder):
        return "leave", "outside the worktrees folder", None
    if t.prunable:
        return "leave", "its folder is gone (`git worktree prune` clears the entry)", None
    if not t.branch:
        return "leave", "detached, no branch", None
    if t.locked:
        return "leave", "locked", None
    try:
        prs = pulls(slug, t.branch)
    except Exception as e:      # a lookup that failed says nothing about the branch
        return "leave", f"unknown: GitHub could not be asked ({str(e).splitlines()[0][:120]})", None
    opened = [p for p in prs if p["state"] == "open"]
    if opened:
        return "leave", f"open PR #{opened[0]['number']}", None
    merged = [p for p in prs if p.get("merged_at")]
    if merged:
        pr = next((p for p in merged if p["head"]["sha"] == t.head), None)
        if pr is None:
            return "leave", (f"merged PR #{merged[0]['number']}, but the local tip {t.head[:7]} is not its head "
                             f"{merged[0]['head']['sha'][:7]}"), None
        try:
            left = changes(t.path)
        except Failed as e:
            return "leave", f"merged PR #{pr['number']}, but its files could not be read ({e})", None
        if left:
            return "leave", f"merged PR #{pr['number']}, but changed: {len(left)} file(s), first {left[0]}", None
        return "remove", f"merged PR #{pr['number']}", pr
    why = f"closed unmerged PR #{prs[0]['number']}" if prs else "no PR" + (", already on main" if on_main(t, live) else "")
    return "leave", why + changed(t.path), None


def changed(tree: Path) -> str:
    """A note for a listed worktree that holds changes, so the list shows what would be lost."""
    try:
        left = changes(tree)
    except Failed:
        return ", its files could not be read"
    return f", {len(left)} changed file(s)" if left else ""


def held(path: Path) -> bool:
    """Windows: a folder another process stands in or holds open cannot be renamed. Elsewhere: never held."""
    if os.name != "nt":
        return False
    probe = path.with_name(path.name + ".sweep-probe")
    try:
        os.rename(path, probe)
    except OSError:
        return True
    os.rename(probe, path)
    return False


def tidy(folder: Path, top: Path) -> None:
    """Remove the empty folders a branch with a slash left behind, up to the worktrees folder's repo level."""
    while under(folder, top) and norm(folder.parent) != norm(top) and norm(folder) != norm(top):
        try:
            folder.rmdir()      # only an empty folder; anything else stays
        except OSError:
            return
        folder = folder.parent


def remove(t: Tree, live: Path, pr: dict) -> str:
    """Read the tip and the files again, then remove the worktree and, once that worked, its branch, and the
    branch only if it still points at the pull request's head."""
    if under(Path.cwd(), t.path):
        return "left: the shell stands in it"
    if held(t.path):
        return "left: another process holds the folder"
    try:
        tip = run(["git", "rev-parse", "HEAD"], cwd=t.path).strip()
        if tip != pr["head"]["sha"]:
            return f"left: its tip moved to {tip[:7]} since it was judged"
        left, caches = status(t.path)
        if left:
            return "left: it changed since it was judged"
    except Failed as e:
        return f"left: it could not be read again ({e})"
    try:
        for cache in caches:            # only what git calls untracked or ignored: a tracked file stays
            target = t.path / cache
            shutil.rmtree(target) if target.is_dir() else target.unlink(missing_ok=True)
        run(["git", "worktree", "remove", str(t.path)], cwd=live)
    except (Failed, OSError) as e:
        return f"left: it could not be removed ({e})"
    tidy(t.path.parent, Path(config()["worktrees"]))
    try:
        run(["git", "update-ref", "-d", f"refs/heads/{t.branch}", pr["head"]["sha"]], cwd=live)
    except Failed as e:
        return f"removed, but the branch {t.branch} stays ({e})"
    return "removed"


def sweep(write: bool, only: list[str] | None = None) -> list[str]:
    """One line per worktree of the pipeline repos, with what was done or would be done."""
    cfg = config()
    folder = Path(cfg["worktrees"])
    lines = []
    for r in cfg["repos"]:
        if only and not any(k.lower() in (r["slug"].lower(), r["slug"].split("/")[1].lower()) for k in only):
            continue
        slug, live = r["slug"], Path(r["path"])
        try:
            run(["git", "fetch", "origin", "--quiet"], cwd=live)
        except Failed as e:
            lines.append(f"- {slug}: could not fetch, 'already on main' may be stale ({e})")
        try:
            found = trees(live)
        except Failed as e:
            lines.append(f"- {slug}: its worktrees could not be listed ({e})")
            continue
        for t in found:
            verdict, why, pr = judge(t, slug, folder, live)
            name = f"{t.path.as_posix()} ({t.branch or t.head[:7]})"
            if verdict == "leave":
                lines.append(f"- left: {name}: {why}")
            elif not write:
                lines.append(f"- would remove: {name}: {why}")
            else:
                done = remove(t, live, pr)
                head, _, rest = done.partition(": ")
                lines.append(f"- {head}: {name}: {why}" + (f"; {rest}" if rest else ""))
    return lines


def new(repo: str, branch: str) -> Path:
    r = repo_entry(repo)
    live = Path(r["path"])
    tree = Path(config()["worktrees"]) / r["slug"].split("/")[1] / branch
    if tree.exists():
        raise Failed(f"{tree.as_posix()} is already there; nothing was made")
    run(["git", "fetch", "origin", "main", "--quiet"], cwd=live)
    run(["git", "worktree", "add", "--no-track", "-b", branch, str(tree), "origin/main"], cwd=live)
    return tree


def cli() -> int:
    ap = argparse.ArgumentParser(description="Make worktrees in one place, and clean up the finished ones.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="make a worktree from fresh origin/main and print its path")
    n.add_argument("repo", help="a pipeline repo, as owner/name or name")
    n.add_argument("branch")
    s = sub.add_parser("sweep", help="list the worktrees; with --write remove the finished ones")
    s.add_argument("--write", action="store_true")
    s.add_argument("--repo", action="append", help="only this pipeline repo (repeatable)")
    a = ap.parse_args()
    if a.cmd == "new":
        print(new(a.repo, a.branch).as_posix())
        return 0
    lines = sweep(a.write, a.repo)
    print("\n".join(lines) if lines else "- no worktrees")
    return 0


if __name__ == "__main__":
    main(cli)
