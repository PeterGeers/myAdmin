"""CI/pre-commit guard: no non-test source file may exceed the 800-line ceiling.

The code-quality scan MEASURES file length (``prompt-code-quality.md`` dimension 1): files 500–800,
files > 1000, and the total MASS inside > 500-line files. It deliberately does not enforce anything.
Enforcement lives here, because a measurement nobody gates on decays: ``code-quality-fixes-2026-12-01``
task 14 drove the tree to ZERO non-test source files over 800 lines on 2026-12-03, and by 2026-12-09
one file had already reopened the gap (``sam/members/domain/execute_and_deliver.py``, 802 lines) —
silently, through a feature PR. This guard makes that class of regression FAIL instead of accumulate.

The rule (steering ``12-project-structure.md`` §"File size ceiling"):

  · CEILING = 800 lines, strict ``>`` (800 passes, 801 fails), uniform across all planes;
  · the scan set is the code-quality scan's "source file" set, defined once in the constants below
    (test files, build output, dependencies and barrels are never counted);
  · a file that must stay over the ceiling needs a REVIEWED ``ALLOW_LIST`` entry in this file — never
    a suppression comment (the steering 39 allow-list rule);
  · fix by splitting along a cohesion seam and keeping the original module as the facade, so every
    public import still resolves and behaviour is unchanged.

Line counting is ``wc -l`` semantics (newline bytes), so this guard and the scan can never disagree by
one at the 800/801 boundary.

Usage::

    python backend/scripts/check_file_length_ceiling.py                 # full scan (CI + local)
    python backend/scripts/check_file_length_ceiling.py --report-only   # print, always exit 0
    python backend/scripts/check_file_length_ceiling.py FILE ...        # staged-file mode (hook)

Exit codes: 0 = clean, 1 = violations (or a stale allow-list entry), 2 = usage/IO error. Stdlib only,
no network, sub-second.
"""

from __future__ import annotations

import fnmatch
import sys
from pathlib import Path
from typing import NamedTuple

__all__ = [
    "ALLOW_LIST",
    "CEILING",
    "EXCLUDED_FILENAMES",
    "PRUNED_DIRS",
    "SCAN_ROOTS",
    "SOURCE_SUFFIXES",
    "TEST_PATTERNS",
    "Violation",
    "check_paths",
    "count_lines",
    "is_source_file",
    "main",
    "plane_of",
    "report",
    "scan",
    "stale_allow_list",
]

#: The hard ceiling. Strict ``>``: 800 lines pass, 801 fail.
CEILING = 800

#: Directories scanned when no paths are passed (repo-root-relative, posix).
SCAN_ROOTS = ("backend/src", "sam", "frontend/src")

#: Suffixes that carry source code.
SOURCE_SUFFIXES = (".py", ".ts", ".tsx")

#: Path segments never entered (dependencies, build output, caches, tests).
PRUNED_DIRS = frozenset(
    {
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        "build",
        "dist",
        ".hypothesis",
        ".aws-sam",
        "tests",
        "__tests__",
        "__mocks__",
    }
)

#: Filenames never counted: barrels/indexes (an import list, not code) and test bootstrap.
EXCLUDED_FILENAMES = frozenset({"__init__.py", "conftest.py"})

#: Filename patterns that identify test files.
TEST_PATTERNS = ("test_*.py", "*_test.py", "*.test.*", "*.spec.*")

#: Reviewed exceptions — repo-root-relative posix path -> (reason, line count at exemption time).
#: EMPTY at ship: the baseline is clean, so no entry is needed. Adding one is a reviewed change;
#: a STALE entry (path gone, path now under the ceiling, path not a source file) FAILS the guard.
ALLOW_LIST: dict[str, tuple[str, int]] = {}


class Violation(NamedTuple):
    """One file over the ceiling."""

    path: str
    lines: int
    overage: int
    plane: str


def count_lines(path: Path) -> int:
    """Return ``wc -l`` semantics: the number of newline bytes in ``path``.

    A final line without a trailing newline does not count, exactly like ``wc -l`` — the scan
    measures the same way, so the guard and the scan agree at the 800/801 boundary. Reading bytes
    also means a non-UTF-8 file cannot raise here.
    """
    return path.read_bytes().count(b"\n")


def is_source_file(rel_path: str, roots: tuple[str, ...] | None = None) -> bool:
    """True iff ``rel_path`` (repo-root-relative, posix) is counted by this guard.

    The single executable definition of "source file": under a scanned root, a source suffix,
    no pruned directory segment, no excluded filename (barrel / conftest), no test pattern, and
    not a TypeScript declaration file.
    """
    rel = rel_path.replace("\\", "/")
    name = rel.rsplit("/", 1)[-1]
    if name.endswith(".d.ts"):
        return False
    if not name.endswith(SOURCE_SUFFIXES):
        return False
    scanned = SCAN_ROOTS if roots is None else roots
    if not any(rel == root or rel.startswith(root + "/") for root in scanned):
        return False
    if any(part in PRUNED_DIRS for part in rel.split("/")[:-1]):
        return False
    if name in EXCLUDED_FILENAMES:
        return False
    return not any(fnmatch.fnmatch(name, pattern) for pattern in TEST_PATTERNS)


def plane_of(rel_path: str) -> str:
    """Map a repo-root-relative path to its plane label (for grouped output)."""
    if rel_path.startswith("backend/"):
        return "backend"
    if rel_path.startswith("sam/"):
        return "sam"
    if rel_path.startswith("frontend/"):
        return "frontend"
    return "other"


def scan(
    repo_root: Path = Path("."),
    allow_list: dict[str, tuple[str, int]] | None = None,
) -> list[Violation]:
    """Scan every source file under ``SCAN_ROOTS`` and return the files over ``CEILING``."""
    exempt = ALLOW_LIST if allow_list is None else allow_list
    repo_root = Path(repo_root)
    violations: list[Violation] = []
    for rel_root in SCAN_ROOTS:
        base = repo_root / rel_root
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(repo_root).as_posix()
            if not is_source_file(rel) or rel in exempt:
                continue
            lines = count_lines(path)
            if lines > CEILING:
                violations.append(Violation(rel, lines, lines - CEILING, plane_of(rel)))
    return violations


def check_paths(
    repo_root: Path,
    rel_paths: list[str],
    allow_list: dict[str, tuple[str, int]] | None = None,
) -> list[Violation]:
    """Check only the given repo-root-relative paths (pre-commit staged-file mode).

    Paths outside the scan set (tests, build output, non-source suffixes) are skipped silently —
    the hook must not fail because a test file was staged. A path that no longer exists is skipped
    too (a race with a build step is not a violation).
    """
    exempt = ALLOW_LIST if allow_list is None else allow_list
    repo_root = Path(repo_root)
    violations: list[Violation] = []
    for raw in dict.fromkeys(rel_paths):
        rel = Path(raw).as_posix().removeprefix("./")
        if not is_source_file(rel) or rel in exempt:
            continue
        path = repo_root / rel
        if not path.is_file():
            continue
        lines = count_lines(path)
        if lines > CEILING:
            violations.append(Violation(rel, lines, lines - CEILING, plane_of(rel)))
    return violations


def stale_allow_list(
    repo_root: Path = Path("."),
    allow_list: dict[str, tuple[str, int]] | None = None,
) -> tuple[list[str], list[str]]:
    """Return ``(violations, warnings)`` about the allow-list itself.

    An exemption may not outlive its reason: a listed path that is missing, no longer a source
    file, or no longer over the ceiling is a violation. A recorded count that merely drifted is a
    warning — the entry still exempts, and line drift inside a grandfathered file is expected.
    """
    exempt = ALLOW_LIST if allow_list is None else allow_list
    repo_root = Path(repo_root)
    violations: list[str] = []
    warnings: list[str] = []
    for rel, (reason, recorded) in sorted(exempt.items()):
        path = repo_root / rel
        if not is_source_file(rel):
            violations.append(
                f"{rel}: not in the scan set — the entry exempts nothing ({reason})"
            )
        elif not path.is_file():
            violations.append(f"{rel}: does not exist — retire the allow-list entry")
        else:
            lines = count_lines(path)
            if lines <= CEILING:
                violations.append(
                    f"{rel}: {lines} lines is within the ceiling — retire the entry"
                )
            elif lines != recorded:
                warnings.append(
                    f"{rel}: {lines} lines (recorded {recorded}) — update the count"
                )
    return violations, warnings


def report(
    violations: list[Violation],
    stale: list[str],
    warnings: list[str],
    report_only: bool = False,
) -> None:
    """Print the human report: offenders grouped by plane, stale entries, then how to fix."""
    print(
        f"File length ceiling — {CEILING} lines "
        f"(non-test source: {', '.join(SCAN_ROOTS)})"
    )

    by_plane: dict[str, list[Violation]] = {}
    for violation in violations:
        by_plane.setdefault(violation.plane, []).append(violation)
    for plane in ("backend", "sam", "frontend", "other"):
        group = by_plane.get(plane)
        if not group:
            continue
        print()
        print(f"{plane} ({len(group)} file(s) over the ceiling)")
        for violation in group:
            print(
                f"  {violation.lines}  (over by {violation.overage})  {violation.path}"
            )

    for warning in warnings:
        print(f"WARN  {warning}")
    for entry in stale:
        print(f"FAIL  stale allow-list entry — {entry}")

    if violations:
        print()
        print(f"{len(violations)} file(s) over the {CEILING}-line ceiling.")
        print()
        print("How to fix — split, do not suppress:")
        print(
            "  · extract a cohesive helper/sub-module and keep the original module as the facade,"
        )
        print(
            "    so every public import still resolves and behaviour is unchanged; the split"
        )
        print(
            '    convention lives in .kiro/steering/12-project-structure.md §"File size ceiling".'
        )
        print(
            "  · a suppression comment is NOT an allow-list entry; a reviewed ALLOW_LIST entry in"
        )
        print("    this script is the only sanctioned exception.")
        print(
            "  · do not delete or shrink a test to get under the line — tests are already out of"
        )
        print("    scope.")
    elif not stale:
        mode = " (report-only)" if report_only else ""
        print(f"\nOK — 0 files over the {CEILING}-line ceiling{mode}.")


def _usage() -> None:
    print(
        "usage: check_file_length_ceiling.py [--report-only] [FILE ...]",
        file=sys.stderr,
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    report_only = False
    paths: list[str] = []
    for arg in args:
        if arg == "--report-only":
            report_only = True
        elif arg.startswith("-"):
            _usage()
            return 2
        else:
            paths.append(arg)

    repo_root = Path(".")
    try:
        if paths:
            violations = check_paths(repo_root, paths)
        else:
            missing = [root for root in SCAN_ROOTS if not (repo_root / root).is_dir()]
            if missing:
                print(
                    "ERROR "
                    + ", ".join(missing)
                    + " not found — run from the repo root",
                    file=sys.stderr,
                )
                return 2
            violations = scan(repo_root)
    except OSError as exc:
        print(
            f"ERROR cannot read {exc.filename or '?'}: {exc.strerror or exc}",
            file=sys.stderr,
        )
        return 2

    stale, warnings = stale_allow_list(repo_root)
    report(violations, stale, warnings, report_only=report_only)

    if report_only:
        return 0
    return 1 if violations or stale else 0


if __name__ == "__main__":
    sys.exit(main())
