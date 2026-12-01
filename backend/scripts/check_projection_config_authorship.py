"""Guard-rail: the Flask plane never AUTHORS a ``config#*`` projection row.

``config#scope`` / ``config#fields`` / ``config#mail`` have exactly ONE author: the
SAM/Lambda module plane (``MembersConfigWriteRepository`` via
``PUT /members/config/{scope,fields,mail}``; spec 02 tasks 1.15 / 3.7 / 5.8, split
ownership Req 11.1/11.2). :class:`services.projection_sync.ProjectionSync` owns
``tenant`` / ``module#…`` / ``role#…`` / ``scopegrant#…`` only and emits ZERO ``config#*``
rows. The ``build_config_*_row`` builders stay in ``backend/src/services/`` because the
builder unit tests, the round-trip/equivalence tests and the one-off migration scripts
call them directly.

That leaves ONE silent regression available: re-wiring a builder CALL into Flask code
(most plausibly back into ``ProjectionSync.sync_administration``) recreates the two-writer
split-brain — Flask-projected content fighting the SAM-authored row for the same key,
with nothing failing unless a property test happens to pin that exact case.

This guard makes the boundary NON-BYPASSABLE using AST static analysis (stdlib only): a
CALL to ``build_config_scope_row`` / ``build_config_fields_row`` / ``build_config_mail_row``
anywhere under ``backend/src/`` fails the build. Importing or re-exporting them is fine
(that is the facade contract); CALLING them from Flask code is not.

A genuinely sanctioned new call site is a REVIEWED allow-list addition (steering 39:
fix the call site, never suppress the guard).

Usage:
    python backend/scripts/check_projection_config_authorship.py          # scan backend/src
    python backend/scripts/check_projection_config_authorship.py [path ...]

Exit code 0 = clean, 1 = violations found, 2 = scan root missing.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCAN_ROOT = _ROOT / "backend" / "src"

# The three SAM-owned row builders. Calling one of these from Flask code IS the
# split-ownership violation this guard exists to stop.
CONFIG_ROW_BUILDERS = frozenset(
    {
        "build_config_scope_row",
        "build_config_fields_row",
        "build_config_mail_row",
    }
)

# Reviewed exceptions (posix paths relative to the repo root). Empty by design: today
# NO Flask module calls a config#* builder, so a new entry must be justified in review.
ALLOWED_FILES: set[str] = set()

EXCLUDED_DIRS = {"__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache"}


def _call_name(node: ast.Call) -> str | None:
    """Return the called function's simple name for ``f(..)`` / ``mod.f(..)`` calls."""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def check_file(filepath: Path, allowed_files: set[str] | None = None) -> list[str]:
    """Return violation messages for one file ([] = clean or allow-listed)."""
    filepath = Path(filepath)
    if allowed_files is not None:
        rel = filepath.as_posix().replace("\\", "/").lstrip("./")
        if rel in allowed_files:
            return []

    try:
        tree = ast.parse(filepath.read_text(encoding="utf-8"))
    except (SyntaxError, PermissionError, UnicodeDecodeError):
        # A file that cannot be parsed is not this guard's finding (ruff/py_compile
        # own that); silently skipping keeps the guard single-purpose.
        return []

    violations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in CONFIG_ROW_BUILDERS:
                violations.append(
                    f"{filepath}:{node.lineno}: CALL to '{name}' from Flask code — the "
                    "SAM plane (MembersConfigWriteRepository) is the SOLE author of "
                    "config#* rows (spec 02 1.15/3.7/5.8, Req 11.1/11.2). Importing the "
                    "builder is fine; calling it here re-creates the two-writer "
                    "split-brain. Fix the call site, do NOT suppress the guard "
                    "(steering 39)."
                )
    return violations


def _iter_py_files(root: Path, excluded_dirs: set[str] | None = None):
    """Yield ``.py`` files under ``root``, skipping excluded directory names."""
    excluded_dirs = EXCLUDED_DIRS if excluded_dirs is None else excluded_dirs
    for entry in sorted(root.iterdir()):
        if entry.is_dir():
            if entry.name in excluded_dirs:
                continue
            yield from _iter_py_files(entry, excluded_dirs)
        elif entry.is_file() and entry.suffix == ".py":
            yield entry


def scan_directory(root: Path, allowed_files: set[str] | None = None) -> list[str]:
    """Scan every ``.py`` file under ``root`` for config#* builder CALLS."""
    root = Path(root)
    allowed = ALLOWED_FILES if allowed_files is None else allowed_files
    violations = []
    for py_file in _iter_py_files(root):
        rel = py_file.as_posix().replace("\\", "/").lstrip("./")
        if rel in allowed:
            continue
        violations.extend(check_file(py_file))
    return violations


def main(argv=None) -> int:
    """CLI entry point: scan the given paths, or ``backend/src`` by default."""
    paths = sys.argv[1:] if argv is None else list(argv)
    violations = []

    if paths:
        for arg in paths:
            target = Path(arg)
            if target.is_dir():
                violations.extend(scan_directory(target))
            elif target.is_file() and target.suffix == ".py":
                violations.extend(check_file(target, ALLOWED_FILES))
        checked = ", ".join(paths)
    else:
        if not DEFAULT_SCAN_ROOT.is_dir():
            print(f"ERROR: scan root not found: {DEFAULT_SCAN_ROOT}")
            return 2
        violations = scan_directory(DEFAULT_SCAN_ROOT)
        checked = DEFAULT_SCAN_ROOT.as_posix()

    if violations:
        print(f"Found {len(violations)} config#* authorship violation(s):\n")
        for violation in violations:
            print(f"  [FAIL] {violation}")
        print(
            "\nconfig#scope / config#fields / config#mail are authored by the SAM plane "
            "only; ProjectionSync emits tenant/module/role/scopegrant (Req 11.1/11.2)."
        )
        return 1

    print(f"[OK] No config#* builder calls in {checked} (SAM is the sole author).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
