"""CI/pre-commit guard: the ``.kiro`` context layer must LOAD and point at real artefacts.

``.kiro/steering/*.md`` and ``.kiro/skills/*.md`` are written for the AI tooling as the prime
audience, so a defect here costs tokens on every turn *and* silently misleads every future change
(steering ``40-spec-workflow.md``; the 2026-12-03 code-quality scan found three such files dead on
arrival). This guard makes the three silent-failure modes loud:

  (a) the file does not open with a bare ``---`` on line 1 (a leading space or a stray line before
the fence disables the whole file's inclusion mode and Kiro never loads it);
  (b) the front-matter fence does not CLOSE within the first 6 lines;
  (c) ``inclusion:`` is missing or is not one of the legal Kiro modes
(``auto`` / ``fileMatch`` / ``manual``) — ``always`` looks plausible and is never loaded;
  (d) a ``fileMatch`` file carries no ``fileMatchPattern`` (it can then never load when needed);
  (e) an artefact the file NAMES does not exist (a script, a workflow, or another ``.kiro`` file) —
stale command/path references in an always-on file are worse than stale prose because they are read
and trusted on every turn.

It also PRINTS (never fails on) files over the 100-line ceiling so the over-budget backlog is
visible on every run; trimming them is a separate, reviewed task, not something a guard can decide.

Scope mirrors the sibling AST guards (``check_db_imports.py`` / ``check_sam_config_crud.py``): a
full scan by default, or only the given files in hook mode.

Usage::

    python backend/scripts/check_steering_frontmatter.py            # full scan (CI)
    python backend/scripts/check_steering_frontmatter.py FILE ...   # staged files (hook)

Exit code 0 = clean, 1 = violations found. Stdlib only, no network, sub-second.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

__all__ = [
    "LEGAL_INCLUSION_MODES",
    "LINE_CEILING",
    "MAX_FRONT_MATTER_CLOSE_LINE",
    "SCAN_DIRS",
    "check_file",
    "main",
    "scan_directory",
]

#: Directories scanned when no paths are passed (repo-root-relative).
SCAN_DIRS = (".kiro/steering", ".kiro/skills")

#: The only inclusion modes Kiro recognises. Anything else silently disables the file.
LEGAL_INCLUSION_MODES = frozenset({"auto", "fileMatch", "manual"})

#: The front-matter fence must close by this line (Kiro's practical parsing window).
MAX_FRONT_MATTER_CLOSE_LINE = 6

#: Soft ceiling for every steering/skills file (reported, never enforced).
LINE_CEILING = 100

#: Repo-root-relative references the files may name. A ``scripts/...`` token is also resolved
#: against ``backend/`` because the operational scripts live there (``backend/scripts/railway-db.sh``).
_SCRIPT_REF_RE = re.compile(
    r"(?<![\w/.-])((?:backend/)?scripts/[A-Za-z0-9_./-]+\.(?:py|sh))"
)
_WORKFLOW_REF_RE = re.compile(r"\.github/workflows/[A-Za-z0-9_.-]+\.yml")
_KIRO_MD_REF_RE = re.compile(r"\.kiro/[A-Za-z0-9_./ -]+\.md")


def _front_matter_bounds(lines: list[str]) -> tuple[int, int] | None:
    """Return (start, end) line indices of the front-matter block, or None if unparseable."""
    if not lines or lines[0] != "---":
        return None
    for idx in range(1, min(len(lines), MAX_FRONT_MATTER_CLOSE_LINE)):
        if lines[idx] == "---":
            return 1, idx
    return None


def _missing_references(text: str, repo_root: Path) -> list[str]:
    """Return the repo-root-relative artefacts the text names that do not exist."""
    missing: list[str] = []
    for match in _SCRIPT_REF_RE.finditer(text):
        rel = match.group(1)
        if (repo_root / rel).exists():
            continue
        if not rel.startswith("backend/") and (repo_root / "backend" / rel).exists():
            continue
        missing.append(f"names '{rel}', which does not exist")
    for regex in (_WORKFLOW_REF_RE, _KIRO_MD_REF_RE):
        for match in regex.finditer(text):
            rel = match.group(0)
            if not (repo_root / rel).exists():
                missing.append(f"names '{rel}', which does not exist")
    return missing


def check_file(path: Path, repo_root: Path) -> tuple[list[str], list[str]]:
    """Check one steering/skills file.

    Returns ``(violations, warnings)``. Violations fail the build; warnings (the 100-line ceiling)
    are reported only.
    """
    violations: list[str] = []
    warnings: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except (
        OSError,
        UnicodeDecodeError,
    ) as exc:  # pragma: no cover - unreadable staged file
        return [f"{path}: unreadable ({exc})"], warnings

    lines = text.split("\n")
    try:
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:  # a path outside the repo (hook passed an odd argument)
        rel = path.as_posix()

    if not lines or lines[0] != "---":
        first = lines[0] if lines else "<empty>"
        violations.append(
            f"{rel}:1: front-matter must open with a bare --- on line 1 (found {first!r}); "
            "a leading space or a stray line disables the whole file",
        )

    bounds = _front_matter_bounds(lines)
    if bounds is None and (not lines or lines[0] == "---"):
        violations.append(
            f"{rel}: front-matter does not close with --- within the first "
            f"{MAX_FRONT_MATTER_CLOSE_LINE} lines"
        )

    fm_lines = (
        lines[bounds[0] : bounds[1]] if bounds else lines[1:MAX_FRONT_MATTER_CLOSE_LINE]
    )

    inclusion = None
    pattern_line = None
    for fm_line in fm_lines:
        if fm_line.startswith("inclusion:"):
            inclusion = fm_line.split(":", 1)[1].strip()
        elif fm_line.startswith("fileMatchPattern:"):
            pattern_line = fm_line.split(":", 1)[1].strip()

    if inclusion is None:
        violations.append(f"{rel}: front-matter has no `inclusion:` mode")
    elif inclusion not in LEGAL_INCLUSION_MODES:
        violations.append(
            f"{rel}: `inclusion: {inclusion}` is not a legal Kiro mode "
            f"(use one of {sorted(LEGAL_INCLUSION_MODES)})"
        )
    elif inclusion == "fileMatch" and not pattern_line:
        violations.append(
            f"{rel}: `inclusion: fileMatch` requires a `fileMatchPattern:` "
            "(a fileMatch file without one never loads)"
        )

    violations.extend(
        f"{rel}: {issue}" for issue in _missing_references(text, repo_root)
    )

    line_count = len(lines) - (1 if text.endswith("\n") else 0)
    if line_count > LINE_CEILING:
        warnings.append(
            f"{rel}: {line_count} lines exceeds the {LINE_CEILING}-line ceiling "
            "(always-on context budget — trim or split in a reviewed change)"
        )
    return violations, warnings


def scan_directory(directory: Path, repo_root: Path) -> tuple[list[str], list[str]]:
    violations: list[str] = []
    warnings: list[str] = []
    for path in sorted(directory.glob("*.md")):
        file_violations, file_warnings = check_file(path, repo_root)
        violations.extend(file_violations)
        warnings.extend(file_warnings)
    return violations, warnings


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    repo_root = Path.cwd()

    violations: list[str] = []
    warnings: list[str] = []
    if args:
        for raw in args:
            path = Path(raw)
            if not path.exists():
                continue
            file_violations, file_warnings = check_file(path, repo_root)
            violations.extend(file_violations)
            warnings.extend(file_warnings)
    else:
        for scan_dir in SCAN_DIRS:
            directory = repo_root / scan_dir
            if directory.is_dir():
                dir_violations, dir_warnings = scan_directory(directory, repo_root)
                violations.extend(dir_violations)
                warnings.extend(dir_warnings)

    for warning in warnings:
        print(f"WARN  {warning}")
    for violation in violations:
        print(f"FAIL  {violation}")

    if violations:
        print(
            f"\ncheck_steering_frontmatter: {len(violations)} violation(s) — the file(s) above "
            "do not load or name a missing artefact.",
            file=sys.stderr,
        )
        return 1

    checked = f"{len(args)} file(s)" if args else "all files"
    print(
        f"check_steering_frontmatter: OK ({checked} checked, {len(warnings)} over-ceiling warning(s))."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
