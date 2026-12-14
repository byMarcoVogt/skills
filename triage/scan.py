"""The mechanical half of Triage: what can be read from an issue without judgement.

    python scan.py --repo owner/name [--issue N ...] [--closed]

Prints one JSON object per issue, sorted by number, and nothing else, so two runs over the same issues print
the same lines. Per issue: its header fields as `process/header.md` defines them (an empty field or
`_No response_` is missing), who filed it, a hash of its body, the last verdict Triage wrote and whether the
issue changed since. It reads through `gh` and writes nothing.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys

FIELDS = [("Intent", "intent"), ("Acceptance Criteria", "acceptance_criteria"),
          ("Size", "size"), ("Dependencies", "dependencies")]
EMPTY = {"", "_no response_"}
AGENT_LINE = "Filed by an agent."
MARKER = re.compile(r"<!--\s*triage:\s*verdict=(?P<verdict>[\w-]+)\s+sha=(?P<sha>[0-9a-f]+)"
                    r"(?:\s+reason=(?P<reason>.*?))?\s*-->")
ONE_PARAGRAPH = {"size", "dependencies"}  # free context may follow them below a blank line
DEPENDENCY = re.compile(r"#\d+|plans/")  # header.md: issues as owner/repo#N, plans by their path


def body_sha(body: str) -> str:
    """A short hash of the body, blind to line endings and trailing space."""
    text = "\n".join(line.rstrip() for line in (body or "").replace("\r\n", "\n").split("\n")).strip()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def header(body: str) -> dict:
    """The four header fields from `### ` sections; None where a field is absent, empty or `_No response_`."""
    raw, name, lines = {}, None, []
    for line in (body or "").replace("\r\n", "\n").split("\n"):
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            if name is not None:
                raw[name] = "\n".join(lines)
            name, lines = m.group(1).strip().lower(), []
        elif name is not None:
            lines.append(line)
    if name is not None:
        raw[name] = "\n".join(lines)
    sections = {k: v.strip() for k, v in raw.items()}
    out = {}
    for label, key in FIELDS:
        value = sections.get(label.lower())
        if value is not None and key in ONE_PARAGRAPH:
            # The form writes one blank line under the heading; more means the field was left blank.
            value = "" if raw[label.lower()].startswith("\n\n") else value.split("\n\n")[0].strip()
        out[key] = None if value is None or value.strip().lower() in EMPTY else value
    if out["size"] is not None and out["size"].strip() not in ("Small", "Large"):
        out["size"] = None
    deps = out["dependencies"]
    if deps is not None and deps.strip().lower() != "none" and not all(
            DEPENDENCY.search(line) for line in deps.splitlines() if line.strip()):
        out["dependencies"] = None
    return out


def last_verdict(comments: list) -> tuple[dict | None, int]:
    """The newest Triage marker, and how many comments by others came after it."""
    verdict, after = None, 0
    for c in comments or []:
        m = MARKER.search(c.get("body") or "")
        if m:
            verdict, after = {"verdict": m.group("verdict"), "sha": m.group("sha"),
                              "reason": (m.group("reason") or "").strip() or None}, 0
        else:
            after += 1
    return verdict, after


def describe(issue: dict) -> dict:
    body = issue.get("body") or ""
    fields = header(body)
    sha = body_sha(body)
    verdict, after = last_verdict(issue.get("comments"))
    return {
        "number": issue["number"],
        "title": issue["title"],
        "state": issue["state"],
        "state_reason": issue.get("stateReason") or None,
        "labels": sorted(label["name"] for label in issue.get("labels") or []),
        "author": (issue.get("author") or {}).get("login"),
        "filed_by_agent": body.rstrip().endswith(AGENT_LINE),
        "header": fields,
        "missing": [key for _, key in FIELDS if fields[key] is None],
        "body_sha": sha,
        "verdict": verdict,
        "changed": None if verdict is None else (verdict["sha"] != sha or after > 0 or not verdict["reason"]
                                                 or verdict["reason"].startswith("test-pending")),
    }


def fetch(repo: str, closed: bool) -> list:
    cmd = ["gh", "issue", "list", "--repo", repo, "--limit", "1000", "--state", "all" if closed else "open",
           "--json", "number,title,body,labels,author,state,stateReason,comments"]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=True).stdout)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--issue", type=int, action="append", help="only these issues (repeatable)")
    ap.add_argument("--closed", action="store_true", help="closed issues too, to find repeats and duplicates")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    issues = fetch(args.repo, args.closed)
    if args.issue:
        issues = [i for i in issues if i["number"] in set(args.issue)]
    for issue in sorted(issues, key=lambda i: i["number"]):
        print(json.dumps(describe(issue), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
