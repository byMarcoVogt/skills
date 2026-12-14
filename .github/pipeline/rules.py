"""The pipeline's rules as pure functions. GitHub (gate.py) and the local git hooks call the same code.

No network and no git in here, so every rule can be tested offline (tests/test_rules.py).
"""
import hashlib
import re

TITLE = re.compile(r"^(fix|feat|feat!): \S")
UNDO_TITLE = re.compile(r"^fix: undo (?P<skill>[a-z0-9][a-z0-9-]*) to v(?P<version>\d+(?:\.\d+){1,2})\b")
VERSION_LINE = re.compile(r"""^(?P<head>\s*version:\s*)(?P<q>["']?)(?P<v>\d+(?:\.\d+){1,2})(?P=q)\s*$""")
# Evidence is posted from the owner's account, so the marker itself has to say who checked: the model and the
# reasoning effort it ran at. 'unknown' is allowed where a value cannot be had; leaving them out is not.
MODEL, EFFORT = r"[A-Za-z0-9._:/-]+", r"[A-Za-z0-9._-]+"      # evidence.py checks its values against the same two
EVIDENCE = re.compile(r"<!-- pipeline-evidence kind=(review|qa) sha=([0-9a-f]{40}) result=(pass|fail|done|skipped)"
                      rf"(?: model=({MODEL})?)?(?: effort=({EFFORT})?)?(?: files=([0-9a-f]{{64}}))? -->")
UNSIGNED = "unsigned"                # evidence that does not name its model and effort
EVIDENCE_KINDS = ("review", "qa")
# What each kind may say. The gate records that a review took place ('done'; a legacy 'pass' counts the same) and
# asks for a qa report that passed or for a reason why qa was left out ('skipped'). A 'fail' blocks in both.
RESULTS = {"review": ("done", "pass", "fail"), "qa": ("pass", "skipped", "fail")}
PROTECTED = (".github/",)            # the checks that judge a PR, the guards and shared CI: one-way by their paths
# The root files that steer every agent: a change to one needs evidence like a skill change, by the row its Size
# and Door declare. The model map decides who checks and at which effort, so a change to who fills a role, or at
# which effort, is one-way by its content.
MODEL_MAP = "model-map.md"
STEERING_FILES = (MODEL_MAP, "AGENTS.md", "PRINCIPLES.md", "topic-map.md")
STEERING_DIRS = ("process/",)
ROLE_CELLS = ("use", "effort", "if unavailable")   # the model map's columns that say who fills a role, how hard
# Effort scaling (its table lives in ship-it/SKILL.md): a pull request declares its Size and its door in its body,
# one line each, "Size: Small" and "Door: two-way". The gate trusts that declaration only for paths it does not
# decide itself: a change under PROTECTED is one-way whatever the body says.
# Every line that starts with "Size:" or "Door:" counts, whatever follows: a value that is not exactly Small or
# two-way ("Small or Large", "Large (scope expanded)") keeps the PR on the strict row.
SIZE = re.compile(r"^[ \t]*Size:(.*)$", re.I | re.M)
DOOR = re.compile(r"^[ \t]*Door:(.*)$", re.I | re.M)
BUMP = {"fix": 2, "feat": 1, "feat!": 0}   # which part of MAJOR.MINOR.PATCH goes up


def title_kind(title: str) -> str | None:
    """'fix', 'feat' or 'feat!' when the title follows the rule, else None."""
    m = TITLE.match(title or "")
    return m.group(1) if m else None


def parse_version(text: str | None) -> tuple[int, int, int] | None:
    """'2.0' and '2.0.0' both read as (2, 0, 0)."""
    if not text or not re.fullmatch(r"\d+(?:\.\d+){1,2}", text.strip()):
        return None
    parts = [int(p) for p in text.strip().split(".")]
    return tuple(parts + [0] * (3 - len(parts)))


def fmt(version: tuple[int, int, int]) -> str:
    return ".".join(str(p) for p in version)


def bump(version: tuple[int, int, int], kind: str) -> tuple[int, int, int]:
    i = BUMP[kind]
    return tuple(list(version[:i]) + [version[i] + 1] + [0] * (2 - i))


def _frontmatter(skill_md: str) -> tuple[list[str], int]:
    """The lines of SKILL.md and the index of the line that closes the frontmatter (0 if there is none)."""
    lines = (skill_md or "").splitlines()
    if not lines or lines[0].strip() != "---":
        return lines, 0
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines, i
    return lines, 0


def skill_version(skill_md: str | None) -> tuple[int, int, int] | None:
    """The version in the frontmatter of a SKILL.md (metadata.version, or a top-level version)."""
    lines, end = _frontmatter(skill_md or "")
    for line in lines[1:end]:
        m = VERSION_LINE.match(line)
        if m:
            return parse_version(m.group("v"))
    return None


def set_skill_version(skill_md: str, version: tuple[int, int, int]) -> str:
    """SKILL.md with the version written into the frontmatter, added under metadata if it is missing."""
    lines, end = _frontmatter(skill_md)
    if not end:
        raise ValueError("SKILL.md has no frontmatter")
    for i in range(1, end):
        m = VERSION_LINE.match(lines[i])
        if m:
            lines[i] = f'{m.group("head")}"{fmt(version)}"'
            break
    else:
        meta = next((i for i in range(1, end) if lines[i].rstrip() == "metadata:"), None)
        if meta is None:
            lines[end:end] = ["metadata:", f'  version: "{fmt(version)}"']
        else:
            lines.insert(meta + 1, f'  version: "{fmt(version)}"')
    return "\n".join(lines) + ("\n" if skill_md.endswith("\n") else "")


def without_version(skill_md: str) -> str:
    """SKILL.md with the version line blanked: two releases compare equal if only the number differs."""
    lines, end = _frontmatter(skill_md or "")
    return "\n".join("" if 0 < i < end and VERSION_LINE.match(line) else line for i, line in enumerate(lines))


def top_dir(path: str) -> str | None:
    return path.split("/", 1)[0] if "/" in path else None


# Two layouts, one pipeline: the Workbench keeps each skill in skills/<name>/, skills-private keeps it flat in
# <name>/. A skill is known by its name in both: tags, links and the one-skill-per-PR rule use the name.
SKILLS_DIR = "skills"


def skill_dir(path: str) -> str | None:
    """The folder that holds a skill's SKILL.md, if this repo path belongs to a skill: skills/<name> or <name>."""
    parts = path.split("/")
    if parts[0] == SKILLS_DIR and len(parts) > 2:
        return "/".join(parts[:2])
    return parts[0] if len(parts) > 1 else None


def skill_name(folder: str) -> str:
    return folder.rsplit("/", 1)[-1]


def skill_folders(name: str) -> list[str]:
    """Where a skill of this name can live, the Workbench layout first."""
    return [f"{SKILLS_DIR}/{name}", name]


def protected_files(paths: list[str]) -> list[str]:
    return [p for p in paths if p.startswith(PROTECTED)]


def steering_files(paths: list[str]) -> list[str]:
    return [p for p in paths if p in STEERING_FILES or p.startswith(STEERING_DIRS)]


def model_roles(text: str | None) -> dict[str, tuple[str, ...]]:
    """{role: (Use, Effort, If unavailable)} as route reads the model map: the first Markdown table in the file only,
    the role name without backticks and spaces, its first row wins. Cells are lower-cased with spaces collapsed. A map
    whose first table has no Role, Use, Effort and If unavailable columns reads as no roles, so a PR that breaks the
    table or puts another table above it changes every role, as it does for route."""
    roles, head = {}, None
    for line in (text or "").splitlines():
        if not line.strip().startswith("|"):
            if head:
                break
            continue
        cells = [" ".join(c.split()).lower() for c in line.strip().strip("|").split("|")]
        if head is None:
            head = cells
            if not ("role" in head and all(c in head for c in ROLE_CELLS)):
                return {}
        elif not all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            row = dict(zip(head, cells))
            if row.get("role"):
                roles.setdefault(row["role"].strip("` "), tuple(row.get(c, "") for c in ROLE_CELLS))
    return roles


def role_changes(base: str | None, head: str | None) -> list[str]:
    """The roles whose Use, Effort or If unavailable cell differs between two versions of the model map, added or
    removed roles included."""
    old, new = model_roles(base), model_roles(head)
    return sorted(r for r in set(old) | set(new) if old.get(r) != new.get(r))


def small_two_way(body: str | None) -> bool:
    """True only when the body declares Size Small and Door two-way, and nothing else. No declaration, or two that
    disagree, counts as Large and one-way: the strict row."""
    clean = lambda v: v.strip().rstrip(".").strip().lower()
    sizes = {clean(m) for m in SIZE.findall(body or "")}
    doors = {clean(m) for m in DOOR.findall(body or "")}
    return sizes == {"small"} and doors == {"two-way"}


def review_reason(paths: list[str], body: str | None, roles: list[str] = ()) -> str | None:
    """Why this PR needs a review entry, or None when its QA entry is enough (Small, two-way, no one-way path, no
    change to who fills a role or at which effort). roles: the roles the PR changes in the model map (see
    role_changes)."""
    hit = protected_files(paths)
    if hit:
        return f"{hit[0]} is under .github/, which is one-way by its path whatever size the PR declares"
    if roles:
        return (f"{MODEL_MAP} changes who fills the role {roles[0]} or at which effort, which is one-way by its "
                "content whatever the PR declares")
    if not small_two_way(body):
        return "the PR does not declare 'Size: Small' and 'Door: two-way', so it takes the Large row"
    return None


def check_title(title: str) -> tuple[bool, str]:
    if title_kind(title):
        return True, "Title starts with fix:, feat: or feat!:"
    return False, "Title must start with 'fix: ', 'feat: ' or 'feat!: '"


def check_version(title: str, skills: dict[str, tuple[str | None, str | None]]) -> tuple[bool, str]:
    """skills maps each skill folder the PR touches to (SKILL.md on main, SKILL.md in the PR)."""
    kind = title_kind(title)
    if len(skills) > 1:
        return False, "One PR is one change: it touches " + ", ".join(sorted(skills))
    if not skills:
        return True, "No skill changed, so no version is needed"
    (name, (base, head)), = skills.items()
    if head is None:
        return True, f"{name} is removed, so there is no version to bump"
    new = skill_version(head)
    if new is None:
        return False, f"{name}/SKILL.md has no valid version (MAJOR.MINOR.PATCH)"
    old = skill_version(base)
    if old is None:
        return True, f"{name} starts at {fmt(new)}"
    if kind is None:
        return False, "The version follows the title, and the title is not valid yet"
    want = bump(old, kind)
    if new == want:
        return True, f"{name} {fmt(old)} -> {fmt(new)} ({kind})"
    return False, f"{name}: '{kind}:' needs {fmt(old)} -> {fmt(want)}, found {fmt(new)}. Run bump.py"


def check_protected(paths: list[str]) -> tuple[bool, str]:
    """Kept as a status so branch protection on GitHub need not change; it no longer asks for a label."""
    hit = protected_files(paths)
    if not hit:
        return True, "No pipeline file changed"
    return True, f"Changes {hit[0]}: one-way by its path, so the evidence check asks for a review entry"


def files_hash(files: list[dict]) -> str:
    """One id for a PR's content: its changed files (GitHub's pulls/N/files entries) with their blob ids at the
    head commit. A merge of main that leaves these files alone keeps the id; any change to one of them does not."""
    lines = [f"{f['filename']} {'-' if f.get('status') == 'removed' else f.get('sha')}" for f in files]
    lines += [f"{f['previous_filename']} -" for f in files if f.get("previous_filename")]
    lines = sorted(set(lines))      # one sort by file name over all rows: a rename as one row or two is the same
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def find_evidence(comments: list[dict], head_sha: str, owner: str, content: str | None = None) -> dict[str, str]:
    """The newest evidence per kind for this PR's content: {'review': 'done', 'qa': 'fail'}. A comment counts when
    it names this exact commit, or when its files hash equals `content`, the hash of the PR's changed files now.
    Evidence that does not name its model and effort comes back as 'unsigned' and does not count.

    comments: [{'author': login, 'body': text}] oldest first. Only the owner's account counts, and only a
    comment that carries a report below its marker line."""
    found = {}
    for c in comments:
        if (c.get("author") or "").lower() != owner.lower():
            continue
        body = c.get("body") or ""
        m = EVIDENCE.match(body.lstrip())       # the marker opens the comment; one quoted inside a report is text
        if m and m.group(3) not in RESULTS[m.group(1)]:
            continue                            # a result the kind does not take says nothing and replaces nothing
        same = m and (m.group(2) == head_sha or (content and m.group(6) == content))
        if same and body.replace(m.group(0), "").strip():
            # a fail always counts; a pass counts only when it names its model and effort
            found[m.group(1)] = m.group(3) if m.group(3) == "fail" or (m.group(4) and m.group(5)) else UNSIGNED
    return found


def check_evidence(found: dict[str, str], needed: bool, undo_of: str | None = None,
                   review: str | None = "no Small, two-way declaration", one_way_paths: bool = False) -> tuple[bool, str]:
    """review is why a review entry is needed (see review_reason), or None when the QA entry is enough.
    An undo passes without evidence, but not when the PR also changes a one-way path."""
    if undo_of and not one_way_paths:
        return True, f"Undo: the files equal the released {undo_of}"
    if not needed:
        return True, "No skill, pipeline or steering file changed, so no evidence is needed"
    failed = [k for k in EVIDENCE_KINDS if found.get(k) == "fail"]
    if failed:
        return False, "Evidence says fail: " + ", ".join(failed)
    unsigned = [k for k in EVIDENCE_KINDS if found.get(k) == UNSIGNED]
    if unsigned:
        return False, "Evidence does not name its model and effort: " + ", ".join(unsigned)
    if review and "review" not in found:
        return False, f"No review entry for this content: {review}"
    if "qa" not in found:
        return False, "No qa entry for this content: post the qa report or say why qa was left out"
    qa = "QA passed" if found["qa"] == "pass" else "QA was left out, with a reason"
    if "review" in found:
        return True, "Review took place for this content; " + qa
    return True, "Small, two-way: no review needed; " + qa


def previous_release(tags: list[str], skill: str, current: tuple[int, int, int]) -> tuple[str, tuple] | None:
    """The newest tag of this skill below the current version: where undo goes back to."""
    older = []
    for tag in tags:
        name, sep, v = tag.rpartition("--v")
        version = parse_version(v)
        if sep and name == skill and version and version < current:
            older.append((version, tag))
    if not older:
        return None
    version, tag = max(older)
    return tag, version
