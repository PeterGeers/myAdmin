#!/usr/bin/env python3
"""
Guard-rail: branch protection is COMMITTED CONFIG, not click-ops.

`.github/rulesets/*.json` is the single source of truth for this repository's branch
rulesets (steering 43-cicd-deploys.md). Each file is a copy of ONE live ruleset,
exported from the API, and `scripts/apply_branch_rulesets.sh` re-applies it. This
script compares the committed file against the LIVE ruleset and fails on drift, so a
settings accident (a ruleset flipped to `evaluate`, a bypass actor added, a required
check dropped, merge methods widened) is caught instead of being discovered later via
a "your main branch isn't protected"-style banner that turns out to be a false alarm.

Checks:
  1. every committed file has the required keys, a numeric `id`, and `target: branch`;
  2. the file's `name` matches its filename stem;
  3. ids are unique across the committed files;
  4. the LIVE ruleset (fetched by `id`) matches the file on the six canonical keys
     (`name` / `target` / `enforcement` / `bypass_actors` / `conditions` / `rules`);
  5. `--strict` also fails when the live ruleset is unreadable.

Why the comparison is ORDER-INSENSITIVE: GitHub does not preserve list order for
`rules`, `required_status_checks`, `allowed_merge_methods` or `bypass_actors`, so a
byte comparison would flap for no reason. Both sides are canonicalised first.

Why "unreadable" is a WARN by default: reading a ruleset needs the `Administration`
repository permission, which a workflow `GITHUB_TOKEN` cannot be granted — and this
repo does not put admin credentials in CI (steering 43: no stored secrets in CI). CI
therefore gates the committed config structurally via the unit twin
(`backend/tests/unit/test_branch_ruleset_drift.py`), while THIS CLI is the owner-run
drift check — the same "apply/verify from a workstation" model as `terraform plan`.

Usage:
  python3 scripts/check_branch_rulesets.py                  # all files (warn if unreadable)
  python3 scripts/check_branch_rulesets.py --strict         # unreadable live config fails
  python3 scripts/check_branch_rulesets.py --offline        # structural checks only, no network
  python3 scripts/check_branch_rulesets.py --repo OWNER/NAME --ruleset-dir DIR

Exit code 0 = no drift, 1 = drift / structural problem.
"""

from __future__ import annotations

import argparse
import difflib
import json
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RULESET_DIR = _ROOT / ".github" / "rulesets"
DEFAULT_REPO = "PeterGeers/myAdmin"

# The keys the GitHub ruleset API accepts on create/update — and the ONLY keys this
# guard compares. Everything else on a GET response (node_id/created_at/... and the
# `_`-prefixed provenance keys this repo adds) is metadata, not policy.
CANONICAL_KEYS = ("name", "target", "enforcement", "bypass_actors", "conditions", "rules")
REQUIRED_KEYS = CANONICAL_KEYS
VALID_ENFORCEMENT = {"active", "evaluate", "disabled"}


def load_committed(path):
    """Return the parsed committed ruleset at ``path`` (provenance keys stripped)."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return {k: v for k, v in payload.items() if not str(k).startswith("_")}


def _sorted_scalars(values):
    return sorted(values or [])


def _canonical_status_check(check):
    """Canonicalise one required status check (drop nulls, keep context + app id)."""
    return {k: check.get(k) for k in sorted(check) if check.get(k) is not None}


def _canonical_parameters(parameters):
    """Canonicalise a rule's ``parameters`` block (sorted lists, sorted keys)."""
    canonical = {}
    for key in sorted(parameters or {}):
        value = parameters[key]
        if key == "allowed_merge_methods":
            canonical[key] = _sorted_scalars(value)
        elif key == "required_status_checks":
            canonical[key] = sorted(
                (_canonical_status_check(c) for c in value or []),
                key=lambda c: json.dumps(c, sort_keys=True),
            )
        elif isinstance(value, list) and all(isinstance(v, str) for v in value):
            canonical[key] = _sorted_scalars(value)
        elif isinstance(value, list):
            # e.g. required_reviewers: list of dicts — order is not policy.
            canonical[key] = sorted(
                value, key=lambda v: json.dumps(v, sort_keys=True, default=str)
            )
        else:
            canonical[key] = value
    return canonical


def canonicalize(ruleset):
    """Return the order-insensitive, metadata-free form used for the comparison."""
    canonical = {key: ruleset.get(key) for key in CANONICAL_KEYS}
    canonical["bypass_actors"] = sorted(
        canonical.get("bypass_actors") or [],
        key=lambda a: json.dumps(a, sort_keys=True, default=str),
    )
    conditions = canonical.get("conditions") or {}
    canonical["conditions"] = {
        name: {
            "include": _sorted_scalars((spec or {}).get("include")),
            "exclude": _sorted_scalars((spec or {}).get("exclude")),
        }
        for name, spec in sorted(conditions.items())
    }
    canonical["rules"] = sorted(
        (
            {
                "type": rule.get("type"),
                **(
                    {"parameters": _canonical_parameters(rule.get("parameters"))}
                    if rule.get("parameters") is not None
                    else {}
                ),
            }
            for rule in canonical.get("rules") or []
        ),
        key=lambda rule: (rule.get("type") or "", json.dumps(rule, sort_keys=True)),
    )
    return canonical


def diff_ruleset(expected, live):
    """Return a unified diff between a committed ruleset and the live one ([] = in sync)."""
    left = json.dumps(canonicalize(expected), indent=2, sort_keys=True).splitlines()
    right = json.dumps(canonicalize(live), indent=2, sort_keys=True).splitlines()
    if left == right:
        return []
    return list(
        difflib.unified_diff(left, right, fromfile="committed", tofile="live", lineterm="", n=3)
    )


def check_structure(path, ruleset):
    """Return structural problems with ONE committed ruleset file ([] = valid)."""
    path = Path(path)
    problems = []
    missing = [k for k in REQUIRED_KEYS if k not in ruleset]
    if missing:
        problems.append(f"missing required key(s) {missing}")
    if not isinstance(ruleset.get("id"), int):
        problems.append(f"`id` must be an integer ruleset id (got {ruleset.get('id')!r})")
    if ruleset.get("name") != path.stem:
        problems.append(
            f"`name` {ruleset.get('name')!r} must match the filename stem {path.stem!r}"
        )
    if ruleset.get("target") != "branch":
        problems.append(f"`target` must be 'branch' (got {ruleset.get('target')!r})")
    if ruleset.get("enforcement") not in VALID_ENFORCEMENT:
        problems.append(
            f"`enforcement` must be one of {sorted(VALID_ENFORCEMENT)} "
            f"(got {ruleset.get('enforcement')!r})"
        )
    if not isinstance(ruleset.get("bypass_actors"), list):
        problems.append("`bypass_actors` must be a list")
    rules = ruleset.get("rules")
    if not isinstance(rules, list) or not rules:
        problems.append("`rules` must be a non-empty list")
    else:
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict) or not rule.get("type"):
                problems.append(f"rules[{index}] must be an object with a `type`")
    ref_name = (ruleset.get("conditions") or {}).get("ref_name") or {}
    if not ref_name.get("include"):
        problems.append("conditions.ref_name.include must name at least one ref pattern")
    elif ref_name.get("exclude"):
        problems.append(
            "conditions.ref_name.exclude is not allowed: every protected ref must be "
            "covered, never carved out"
        )
    return problems


def load_committed_files(ruleset_dir=DEFAULT_RULESET_DIR):
    """Return ``(files, problems)`` for every committed ruleset file, sorted by name."""
    ruleset_dir = Path(ruleset_dir)
    files = sorted(ruleset_dir.glob("*.json"))
    if not files:
        return [], [f"no committed rulesets found in {ruleset_dir}"]
    return files, []


def load_live(ruleset_id, repo=DEFAULT_REPO):
    """Return ``(payload, error)`` for the live ruleset — never raises."""
    try:
        completed = subprocess.run(
            ["gh", "api", f"repos/{repo}/rulesets/{ruleset_id}"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None, "gh CLI not found on PATH"
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()
        return None, detail[-1] if detail else f"gh api exit {completed.returncode}"
    try:
        return json.loads(completed.stdout), None
    except json.JSONDecodeError as exc:  # pragma: no cover - defensive
        return None, f"unparseable API response: {exc}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--ruleset-dir", default=str(DEFAULT_RULESET_DIR))
    parser.add_argument(
        "--offline", action="store_true", help="structural checks only; do not call GitHub"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail when the live ruleset cannot be read (owner-run; CI cannot read it)",
    )
    args = parser.parse_args(argv)

    files, problems = load_committed_files(args.ruleset_dir)
    live_notes = []
    diffs = []
    seen_ids = {}

    for path in files:
        try:
            committed = load_committed(path)
        except json.JSONDecodeError as exc:
            problems.append(f"{path}: invalid JSON ({exc})")
            continue
        for problem in check_structure(path, committed):
            problems.append(f"{path}: {problem}")

        ruleset_id = committed.get("id")
        if isinstance(ruleset_id, int):
            if ruleset_id in seen_ids:
                problems.append(
                    f"{path}: ruleset id {ruleset_id} is also in {seen_ids[ruleset_id]}"
                )
            seen_ids[ruleset_id] = path
        if args.offline or not isinstance(ruleset_id, int):
            continue

        live, error = load_live(ruleset_id, args.repo)
        if error is not None:
            live_notes.append(f"{path.name} (id {ruleset_id}): unreadable — {error}")
            if args.strict:
                problems.append(f"{path}: live ruleset unreadable and --strict is set — {error}")
            continue
        delta = diff_ruleset(committed, live)
        if delta:
            diffs.append((path, delta))

    for note in live_notes:
        print(f"[WARN] {note}")

    if problems:
        print(f"FAIL: {len(problems)} committed ruleset problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    if diffs:
        print(f"FAIL: {len(diffs)} ruleset(s) DRIFTED from the committed config:")
        for path, delta in diffs:
            print(f"\n  {path.name}:")
            for line in delta:
                print(f"    {line}")
        print(
            "\nEither re-export the file from the live ruleset (accepting the change in a "
            "reviewed PR) or re-apply the committed config with "
            "scripts/apply_branch_rulesets.sh."
        )
        return 1

    checked = "structurally" if args.offline else "against GitHub"
    print(f"OK: {len(files)} committed ruleset(s) validated {checked}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
