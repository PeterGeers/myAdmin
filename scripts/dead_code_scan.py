#!/usr/bin/env python3
"""Dead-code scan (vulture) with the repo's canonical binary, scope and excludes.

Why this exists (2026-12-01): the code-quality prompt called a bare `vulture` and pointed it at
`sam/`, which failed in two ways that both silently corrupted the dead-code dimension.

  1. **Binary.** vulture is installed in `backend/.venv` (pinned in
     `backend/requirements-test.txt`), NOT in the root `.venv`. Under the root venv the bare
     command is `command not found`, so the dimension was skipped or hand-waved; and the CI jobs
     used to install a FLOATING vulture, the exact failure mode `ruff==0.16.5` documents.
  2. **Scope.** `vulture sam` walks `sam/tests` too, and pytest fixtures produce dozens of
     `unused variable` hits (44 on 2026-12-01 across `test_hdcn_backfill.py`,
     `test_field_config_endpoint.py`, ...). Those are test artifacts, not dead source, and they
     drowned the real signal (backend = 0 findings).

What it scans (steering 34/35 layout, `--min-confidence 80` default):
  - `backend/src` + `backend/vulture_whitelist.py`, excluding `src/validate_pattern/`
  - `sam/members` + `sam/shared`, excluding `*/__pycache__/*` and `*/.aws-sam/*` (build copies)

Usage:
  python3 scripts/dead_code_scan.py                 # both planes, source only (canonical)
  python3 scripts/dead_code_scan.py --include-tests  # reproduce the noisy all-files view
  python3 scripts/dead_code_scan.py --min-confidence 90
  python3 scripts/dead_code_scan.py --show-binary    # print the resolved vulture + version

Exit codes: 0 = no findings, 1 = findings, 2 = vulture not resolvable.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_FINDING = re.compile(r"^(?P<path>.+?):(?P<line>\d+): (?P<message>.+)$")
_EXCLUDED_SEGMENTS = ("/__pycache__/", "/.aws-sam/")

PLANES = {
    "backend": {
        "targets": ["backend/src", "backend/vulture_whitelist.py"],
        # Only used by --include-tests, to reproduce the noisy all-files view.
        "test_targets": ["backend/tests"],
        "exclude": "*/validate_pattern/*,*/__pycache__/*",
    },
    "sam": {
        "targets": ["sam/members", "sam/shared"],
        "test_targets": ["sam/tests"],
        "exclude": "*/__pycache__/*,*/.aws-sam/*",
    },
}
# Directories dropped when --include-tests is NOT passed (the canonical scope).
TEST_SEGMENTS = ("/tests/", "/__tests__/")


def resolve_vulture():
    """Return the vulture executable to use (backend venv -> root venv -> PATH), or None."""
    candidates = [
        _ROOT / "backend" / ".venv" / "bin" / "vulture",
        _ROOT / "backend" / ".venv" / "Scripts" / "vulture.exe",
        _ROOT / ".venv" / "bin" / "vulture",
        _ROOT / ".venv" / "Scripts" / "vulture.exe",
    ]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("vulture")


def parse_findings(stdout: str, include_tests: bool):
    """Return ``(findings, excluded_count)`` from vulture output."""
    findings = []
    excluded = 0
    for raw_line in stdout.splitlines():
        match = _FINDING.match(raw_line.strip())
        if not match:
            continue
        path = match.group("path").replace("\\", "/")
        if any(segment in path for segment in _EXCLUDED_SEGMENTS):
            excluded += 1
            continue
        if not include_tests and any(segment in path for segment in TEST_SEGMENTS):
            excluded += 1
            continue
        findings.append(
            (path, int(match.group("line")), match.group("message").strip())
        )
    return findings, excluded


def scan_plane(binary, name, min_confidence, include_tests=False, extra_targets=None):
    """Run vulture for one plane; return ``(findings, excluded_count, raw_stdout)``."""
    plane = PLANES[name]
    canonical = list(plane["targets"])
    if include_tests:
        canonical += list(plane.get("test_targets") or [])
    targets = list(extra_targets or canonical)
    existing = [t for t in targets if (_ROOT / t).exists()]
    if not existing:
        return [], 0, ""
    command = [binary, *existing, "--min-confidence", str(min_confidence)]
    if plane["exclude"]:
        command += ["--exclude", plane["exclude"]]
    completed = subprocess.run(
        command, cwd=str(_ROOT), capture_output=True, text=True, check=False
    )
    findings, excluded = parse_findings(completed.stdout, include_tests)
    return findings, excluded, completed.stdout


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--min-confidence", type=int, default=80)
    parser.add_argument(
        "--include-tests",
        action="store_true",
        help="also report hits inside test files (fixture noise; not the canonical scope)",
    )
    parser.add_argument(
        "--paths", nargs="*", help="override targets (repo-root-relative)"
    )
    parser.add_argument("--show-binary", action="store_true")
    args = parser.parse_args(argv)

    binary = resolve_vulture()
    if not binary:
        print(
            "ERROR: vulture not found. Install the pinned test tool:\n"
            "  backend/.venv/bin/pip install -r backend/requirements-test.txt\n"
            "  (or: python3 -m pip install vulture==2.16)",
            file=sys.stderr,
        )
        return 2
    if args.show_binary:
        version = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, check=False
        ).stdout.strip()
        print(f"vulture: {binary} ({version})")
        return 0

    total_findings = 0
    total_excluded = 0
    for name in PLANES:
        extra = args.paths if args.paths else None
        findings, excluded, raw = scan_plane(
            binary, name, args.min_confidence, args.include_tests, extra
        )
        total_findings += len(findings)
        total_excluded += excluded
        print(
            f"=== {name}: {len(findings)} finding(s) at >={args.min_confidence}% confidence"
        )
        for path, line, message in findings:
            print(f"  {path}:{line}: {message}")
        if not findings and not raw.strip() and not extra:
            print("  (vulture reported nothing)")

    if total_excluded and not args.include_tests:
        print(
            f"\n({total_excluded} hit(s) suppressed: build copies / test files -- not dead source)"
        )
    print(
        f"\nTOTAL: {total_findings} dead-code finding(s); "
        f"scope={'all files' if args.include_tests else 'source only'}"
    )
    return 1 if total_findings else 0


if __name__ == "__main__":
    sys.exit(main())
