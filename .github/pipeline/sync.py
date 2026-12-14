"""Make this machine match main: pull each live clone and link its skills into the skills folder.

    python sync.py                      all pipeline repos
    python sync.py --adopt route        replace an existing plain folder by the link; the folder is moved to a backup

A skill is linked, never copied: ~/.claude/skills/<name> is a directory junction onto the skill's folder in its
live clone (<name>/ in a flat repo, skills/<name>/ in the Workbench), so what is on main is what Claude loads. A
link whose skill moved, to another folder or the other repo, follows it. An existing folder is never replaced
without --adopt.
"""
import argparse
import datetime
import os
import shutil
import subprocess
from pathlib import Path

import rules
from common import NO_WINDOW, Failed, config, main, run


def same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def under(path: str, root: Path) -> bool:
    """Whether path lies inside root (case and slashes as Windows compares them)."""
    return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(root)) + os.sep)


def link(target: Path, at: Path) -> None:
    # bytes, not text: cmd answers in the console's code page, which Python cannot always decode
    p = subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(target)], capture_output=True,
                       creationflags=NO_WINDOW)
    if p.returncode:
        raise Failed(f"Could not link {at}: {(p.stderr or p.stdout).decode('ascii', 'replace').strip()}")


def pull(path: Path) -> list[str]:
    """Fast-forward the live clone to origin/main. Returns what stands in the way, in plain words."""
    branch = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=path).strip()
    if branch != "main":
        return [f"{path} is on branch '{branch}', not on main. Skills are live from main only."]
    run(["git", "fetch", "origin", "--tags", "--prune", "--quiet"], cwd=path)
    p = subprocess.run(["git", "merge", "--ff-only", "--quiet", "origin/main"], cwd=path, capture_output=True, text=True,
                       creationflags=NO_WINDOW)
    if p.returncode:
        return [f"{path} could not move to the newest main: {(p.stderr or p.stdout).strip()[:300]}"]
    return []


def link_target(at: Path) -> str | None:
    """Where a junction or symbolic link points, also when that is gone; None for anything else."""
    try:
        target = os.readlink(at)
    except (OSError, ValueError):
        return None
    return target.removeprefix("\\\\?\\").removeprefix("\\??\\")


def unlink(at: Path) -> None:
    """Remove the link itself, never what it points at: rmdir takes a junction or a directory link off."""
    try:
        os.rmdir(at)
    except OSError:
        at.unlink()


def skill_folders(path: Path) -> list[Path]:
    """Every skill folder of a live clone, in either layout: <name>/SKILL.md or skills/<name>/SKILL.md."""
    found = sorted(path.glob("*/SKILL.md")) + sorted(path.glob(f"{rules.SKILLS_DIR}/*/SKILL.md"))
    return [p.parent for p in found]


def sync(adopt: tuple[str, ...] = ()) -> list[str]:
    cfg = config()
    skills_dir = Path(cfg["skills_dir"]).expanduser()
    repos = [Path(r["path"]) for r in cfg["repos"]]
    problems = []
    homes: dict[str, list[Path]] = {}
    for path in repos:
        problems += pull(path)
        dirty = run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=path).strip()
        if dirty:
            problems.append(f"{path} has edits that are not on main: {dirty.splitlines()[0].strip()} ...")
        for target in skill_folders(path):
            homes.setdefault(target.name, []).append(target)
    for name, targets in sorted(homes.items()):
        at = skills_dir / name
        if name in cfg.get("not_linked", []):
            continue
        if len(targets) > 1:
            # a skill has one home: while it moves between repos both may hold it, and the link stays where it is
            problems.append(f"{name} is in more than one place ({', '.join(map(str, targets))}); {at} is left as it is")
            continue
        target = targets[0]
        if at.exists() and same(target, at):
            continue
        # a link into a pipeline repo is one this pipeline made: it follows its skill when the skill moves (inside
        # its repo or to the other one), also when its old target is gone. A separate folder, or a link to any
        # other place, is replaced only with --adopt.
        pointed = link_target(at)
        ours = pointed is not None and any(under(pointed, r) for r in repos)
        if ours:
            unlink(at)
            print(f"moved the link {at}: its skill now lives in {target}")
        elif at.exists() or pointed is not None:
            if at.name not in adopt:
                problems.append(f"{at} is a separate folder, not the link to {target}. Run sync.py --adopt {at.name}")
                continue
            backup = skills_dir.parent / "skills-backup" / f"{at.name}-{datetime.datetime.now():%Y-%m-%d-%H%M%S}"
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(at), str(backup))
            print(f"moved the old {at.name} folder to {backup}")
        link(target, at)
        print(f"linked {at} -> {target}")
    return problems


def cli() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adopt", action="append", default=[])
    a = ap.parse_args()
    problems = sync(tuple(a.adopt))
    for p in problems:
        print(f"needs attention: {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    main(cli)
