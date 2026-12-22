#!/usr/bin/env python3
"""Check tracked work items and process-document links against repo doc conventions."""
import posixpath
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
ITEM = re.compile(r"\.scratch/[a-z0-9]+(?:[.-][a-z0-9]+)*/.+", re.S)
STATUS = re.compile(r"\s*(?:(?:[-+*]|[0-9]+[.)])\s+)?(?:\*\*)?Status")
LABELS = {
    "needs-triage",
    "needs-info",
    "ready-for-agent",
    "ready-for-human",
    "wontfix",
    "resolved",
}
ATTACHMENTS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".log",
    ".patch",
    ".diff",
    ".jsonl",
    ".junit.xml",
)
DOCUMENT = re.compile(
    r"(?:AGENTS|CONTEXT|README)\.md|docs/(?:adr|agents)/[^/]+\.md|docs/manuals/[^/]+\.html"
)
LINK = re.compile(r'\[[^\]\n]*\]\(((?:[^()\n]|\([^()\n]*\))*)\)|\bhref="([^"\n]*)"')


def layout(path):
    if not ITEM.fullmatch(path):
        yield f"{path}: invalid work item path"


def status(path, text):
    first = None
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            break
        if not STATUS.match(line):
            continue
        if first is not None:
            yield f"{path}:{number}: duplicate of line {first}: {line!r}"
        else:
            first = number
        if line not in {f"Status: {label}" for label in LABELS}:
            yield f"{path}:{number}: invalid status: {line!r}"
    if first is None and posixpath.basename(path) == "spec.md":
        yield f"{path}:1: missing Status line before first ## heading"


def attachments(path):
    if path.endswith(ATTACHMENTS):
        yield f"{path}: tracked attachment"


def prose(text):
    fence = None
    lines = []
    for line in text.splitlines():
        if fence:
            if fence.fullmatch(line):
                fence = None
            lines.append("")
        elif opening := re.match(r" {0,3}(`{3,}|~{3,})", line):
            marker = opening[1]
            fence = re.compile(r" {0,3}%s{%d,}\s*" % (marker[0], len(marker)))
            lines.append("")
        else:
            lines.append(line)
    return re.sub(
        r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)",
        lambda m: " " + "\n" * m[0].count("\n"),
        "\n".join(lines),
        flags=re.S,
    )


def links(path, text, targets):
    for number, line in enumerate(prose(text).splitlines(), 1):
        for match in LINK.finditer(line):
            target = match[1] if match[1] is not None else match[2]
            relative = unquote(target.partition("#")[0])
            if not relative or re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|/", relative):
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), relative))
            if resolved not in targets:
                yield f"{path}:{number}: untracked target {target!r}"


def examples():
    spec = ".scratch/1.3.0-reminders/spec.md"
    doc = "docs/agents/example.md"
    targets = {"docs", "docs/a b.md"}
    yield "layout", layout, [
        (True, spec),
        (True, ".scratch/review-2026-12-19/report.md"),
        (False, ".scratch/Bad_Slug/spec.md"),
        (False, ".scratch/bad--slug/spec.md"),
    ]
    yield "status", status, [
        (True, spec, "Status: resolved\n## Comments\nStatus: old"),
        (True, "issue.md", ""),
        (False, spec, "## Notes\nStatus: resolved"),
        (False, "issue.md", "**Status:** resolved"),
        (False, "issue.md", "Status: resolved（note）"),
        (False, "issue.md", "- Status: resolved"),
        (False, spec, "Status: ready-for-agent\nStatus: resolved"),
    ]
    yield "attachments", attachments, [
        (True, spec),
        (False, spec + ".junit.xml"),
        (False, ".scratch/1.3.0-reminders/shot.png"),
    ]
    yield "links", links, [
        (True, doc, "[file](../a%20b.md#part) [directory](../)", targets),
        (True, doc, "`[example](missing)`\n~~~md\n[x](missing)\n~~~", targets),
        (False, doc, "[missing](untracked.md)", targets),
        (False, doc, '<a href="missing.html">', targets),
    ]


def self_checks():
    for name, check, cases in examples():
        errors = []
        for valid, path, *args in cases:
            violations = list(check(path, *args))
            if valid:
                errors.extend(violations)
            elif not violations:
                errors.append(f"{path}: accepted invalid input {args[0] if args else path!r}")
        yield f"self-check {name}", errors


def repository_checks():
    output = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=REPO_ROOT,
    )
    tracked = output.decode("utf-8", "surrogateescape").split("\0")[:-1]
    targets = set(tracked)
    for path in tracked:
        targets.update(str(parent) for parent in PurePosixPath(path).parents)

    errors = {"layout": [], "status": [], "attachments": [], "links": []}
    for path in tracked:
        if path.startswith(".scratch/"):
            errors["layout"].extend(layout(path))
            errors["attachments"].extend(attachments(path))
            if not path.endswith(".md"):
                continue
            rule = "status"
        elif DOCUMENT.fullmatch(path):
            rule = "links"
        else:
            continue
        try:
            text = (REPO_ROOT / path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            errors[rule].append(f"{path}: {error}")
            continue
        errors[rule].extend(status(path, text) if rule == "status" else links(path, text, targets))
    yield from errors.items()


def main():
    passed = failed = 0
    for checks in (self_checks, repository_checks):
        for name, errors in checks():
            if errors:
                print(f"FAIL  {name}: " + "; ".join(errors))
                failed += 1
            else:
                print(f"PASS  {name}")
                passed += 1
    print(f"{passed}/{passed + failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
