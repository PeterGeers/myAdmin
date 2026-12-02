"""Unit tests for scripts/check_branch_rulesets.py (branch-protection-as-code guard).

Pins that branch protection is COMMITTED CONFIG, not click-ops: `.github/rulesets/*.json`
is the single source of truth (steering 43-cicd-deploys.md) and the guard must flag any
drift between a committed ruleset and the LIVE GitHub ruleset.

Runs OFFLINE (no network): the live side is simulated with in-memory payloads, so the
required nightly / backend CI suites exercise the guard without the `Administration`
permission a workflow `GITHUB_TOKEN` cannot hold. The owner-run live comparison is
`python3 scripts/check_branch_rulesets.py --strict` (see scripts/apply_branch_rulesets.sh).

Why this exists: GitHub's "Your main branch isn't protected" banner is driven by the
CLASSIC branch-protection object, which is empty on this repo — `main` is protected by
RULESETS. That false alarm is exactly why the real config is now committed + checked:
so "is main actually protected, and with what?" is answerable from the repo.
"""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _ROOT / "scripts" / "check_branch_rulesets.py"
_RULESET_DIR = _ROOT / ".github" / "rulesets"

EXPECTED_RULESETS = {"protect-main-baseline", "release-main", "release-test"}
CODEQL_CONTEXTS = {
    "Analyze (python)",
    "Analyze (javascript-typescript)",
    "Analyze (actions)",
}
SECURITY_CONTEXTS = CODEQL_CONTEXTS | {"GitGuardian Security Checks"}
MAIN_SOURCE_GUARD = "Require source branch test"


def _load_guard():
    spec = importlib.util.spec_from_file_location("check_branch_rulesets", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = _load_guard()
COMMITTED = {path.stem: path for path in sorted(_RULESET_DIR.glob("*.json"))}


def _load(stem):
    return guard.load_committed(COMMITTED[stem])


def _rule(ruleset, rule_type):
    return next(rule for rule in ruleset["rules"] if rule["type"] == rule_type)


def _parameters(ruleset, rule_type):
    return _rule(ruleset, rule_type).get("parameters") or {}


def _contexts(ruleset):
    checks = (
        _parameters(ruleset, "required_status_checks").get("required_status_checks")
        or []
    )
    return {check["context"] for check in checks}


# --- the committed config exists and is well-formed -------------------------


def test_repo_commits_the_three_rulesets():
    assert set(COMMITTED) == EXPECTED_RULESETS, sorted(COMMITTED)


@pytest.mark.parametrize("stem", sorted(EXPECTED_RULESETS))
def test_committed_ruleset_passes_the_structural_check(stem):
    ruleset = _load(stem)
    assert guard.check_structure(COMMITTED[stem], ruleset) == []


def test_ruleset_ids_are_unique_and_match_the_filenames():
    ids = {stem: _load(stem)["id"] for stem in COMMITTED}
    assert len(set(ids.values())) == len(ids), ids
    for stem, ruleset_id in ids.items():
        assert isinstance(ruleset_id, int) and ruleset_id > 0, (stem, ruleset_id)


def test_no_ruleset_allows_a_bypass_actor():
    """Policy: nobody bypasses the protection — not even a repo admin (steering 43)."""
    for stem in COMMITTED:
        assert _load(stem)["bypass_actors"] == [], stem


def test_every_ruleset_is_actively_enforced():
    for stem in COMMITTED:
        assert _load(stem)["enforcement"] == "active", stem


# --- what each ruleset actually protects -----------------------------------


def test_release_main_gates_production():
    ruleset = _load("release-main")
    assert ruleset["conditions"]["ref_name"]["include"] == ["refs/heads/main"]
    assert {rule["type"] for rule in ruleset["rules"]} >= {
        "deletion",
        "non_fast_forward",
        "pull_request",
        "required_status_checks",
    }
    # The promote runbook merges with a MERGE COMMIT to keep phase history.
    assert _parameters(ruleset, "pull_request")["allowed_merge_methods"] == ["merge"]
    # Per the 2026-12-02 simplification (commit 3ffa8f6f), main's required set is the
    # security checks ONLY. Backend Gate and the source guard (`main-source-guard.yml`)
    # still run on the PR but are deliberately NOT required checks: requiring a context
    # produced by PR-dispatch on a promotion coupled every release to GitHub's lag.
    # Exact set (not >=) so re-adding a context has to update this test and steering 43.
    assert _contexts(ruleset) == SECURITY_CONTEXTS


def test_release_main_keeps_the_unattributed_change_approval():
    """Bot/AI-authored commits need an extra human approval (documented decision)."""
    parameters = _parameters(_load("release-main"), "pull_request")
    assert parameters["require_extra_approval_for_unattributed_changes"] is True


def test_release_main_requires_zero_human_approvals_by_design():
    """Solo-maintainer decision (steering 43): PR-only, but self-approval is impossible."""
    parameters = _parameters(_load("release-main"), "pull_request")
    assert parameters["required_approving_review_count"] == 0


def test_release_test_gates_the_test_branch():
    ruleset = _load("release-test")
    assert ruleset["conditions"]["ref_name"]["include"] == ["refs/heads/test"]
    assert _parameters(ruleset, "pull_request")["allowed_merge_methods"] == [
        "merge",
        "squash",
    ]
    assert _contexts(ruleset) >= SECURITY_CONTEXTS
    # The source-branch guard only exists on the test -> main promotion PR.
    assert MAIN_SOURCE_GUARD not in _contexts(ruleset)


def test_baseline_covers_the_default_branch():
    ruleset = _load("protect-main-baseline")
    assert ruleset["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    assert {rule["type"] for rule in ruleset["rules"]} == {
        "deletion",
        "non_fast_forward",
    }


# --- the drift comparison itself -------------------------------------------


@pytest.mark.parametrize("stem", sorted(EXPECTED_RULESETS))
def test_a_committed_ruleset_never_drifts_from_itself(stem):
    ruleset = _load(stem)
    assert guard.diff_ruleset(ruleset, deepcopy(ruleset)) == []


@pytest.mark.parametrize("stem", sorted(EXPECTED_RULESETS))
def test_metadata_and_provenance_keys_do_not_count_as_drift(stem):
    """The API GET adds id/node_id/created_at; the file adds `_note`. Neither is policy."""
    committed = _load(stem)
    live = deepcopy(committed)
    live.pop("_note", None)
    live.update({"id": 1, "node_id": "RRS_x", "created_at": "2026-01-01T00:00:00Z"})
    assert guard.diff_ruleset({**committed, "_note": "provenance"}, live) == []


def test_drift_detected_when_enforcement_is_downgraded():
    committed = _load("release-main")
    live = deepcopy(committed)
    live["enforcement"] = "evaluate"
    delta = guard.diff_ruleset(committed, live)
    assert delta, "a ruleset flipped to evaluate MUST be reported"
    assert any("evaluate" in line for line in delta), delta


def test_drift_detected_when_a_bypass_actor_is_added():
    committed = _load("release-main")
    live = deepcopy(committed)
    live["bypass_actors"] = [
        {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}
    ]
    delta = guard.diff_ruleset(committed, live)
    assert delta, "an added bypass actor MUST be reported"
    assert any("bypass_actors" in line for line in delta), delta


def test_drift_detected_when_a_required_check_is_dropped():
    """A live ruleset that lost a committed required check must be reported."""
    committed = _load("release-main")
    dropped = "GitGuardian Security Checks"
    live = deepcopy(committed)
    parameters = _rule(live, "required_status_checks")["parameters"]
    parameters["required_status_checks"] = [
        check
        for check in parameters["required_status_checks"]
        if check["context"] != dropped
    ]
    delta = guard.diff_ruleset(committed, live)
    assert delta, "a dropped required check MUST be reported"
    assert any(dropped in line for line in delta), delta


def test_drift_detected_when_merge_methods_are_widened():
    committed = _load("release-main")
    live = deepcopy(committed)
    _rule(live, "pull_request")["parameters"]["allowed_merge_methods"] = [
        "merge",
        "squash",
    ]
    assert guard.diff_ruleset(committed, live), "squash on main must be reported"


def test_comparison_is_order_insensitive():
    """GitHub does not preserve list order; reordering must NOT look like drift."""
    committed = _load("release-main")
    live = deepcopy(committed)
    live["rules"] = list(reversed(live["rules"]))
    parameters = _rule(live, "required_status_checks")["parameters"]
    parameters["required_status_checks"] = list(
        reversed(parameters["required_status_checks"])
    )
    assert guard.diff_ruleset(committed, live) == []


# --- structural checks (no network) ----------------------------------------


def test_structural_check_flags_a_name_filename_mismatch(tmp_path):
    ruleset = _load("release-main")
    problems = guard.check_structure(tmp_path / "other-name.json", ruleset)
    assert any("filename stem" in problem for problem in problems), problems


def test_structural_check_flags_a_missing_key():
    ruleset = _load("release-main")
    del ruleset["enforcement"]
    problems = guard.check_structure(COMMITTED["release-main"], ruleset)
    assert any("missing required key" in problem for problem in problems), problems


def test_structural_check_flags_a_ref_exclusion():
    ruleset = _load("release-test")
    ruleset["conditions"]["ref_name"]["exclude"] = ["refs/heads/test"]
    problems = guard.check_structure(COMMITTED["release-test"], ruleset)
    assert any("exclude" in problem for problem in problems), problems


def test_structural_check_flags_an_empty_rules_list():
    ruleset = _load("protect-main-baseline")
    ruleset["rules"] = []
    problems = guard.check_structure(COMMITTED["protect-main-baseline"], ruleset)
    assert any("non-empty list" in problem for problem in problems), problems


# --- the CLI ---------------------------------------------------------------


def test_cli_offline_passes_on_the_committed_files(capsys):
    assert guard.main(["--offline"]) == 0
    assert "validated structurally" in capsys.readouterr().out


def _live_by_id():
    return {
        ruleset["id"]: ruleset
        for ruleset in (_load(stem) for stem in EXPECTED_RULESETS)
    }


def test_cli_reports_drift_and_exits_nonzero(capsys, monkeypatch):
    live = _live_by_id()
    drifted = deepcopy(live[_load("release-main")["id"]])
    drifted["enforcement"] = "evaluate"
    live[drifted["id"]] = drifted
    monkeypatch.setattr(
        guard, "load_live", lambda ruleset_id, repo=None: (live[ruleset_id], None)
    )

    assert guard.main([]) == 1
    out = capsys.readouterr().out
    assert "DRIFTED" in out
    assert "release-main" in out
    assert "apply_branch_rulesets.sh" in out


def test_cli_warns_but_passes_when_the_live_side_is_unreadable(capsys, monkeypatch):
    monkeypatch.setattr(
        guard, "load_live", lambda ruleset_id, repo=None: (None, "HTTP 403")
    )

    assert guard.main([]) == 0
    out = capsys.readouterr().out
    assert "[WARN]" in out and "HTTP 403" in out


def test_cli_strict_fails_when_the_live_side_is_unreadable(monkeypatch):
    monkeypatch.setattr(
        guard, "load_live", lambda ruleset_id, repo=None: (None, "HTTP 403")
    )
    assert guard.main(["--strict"]) == 1


def test_cli_fails_when_the_ruleset_dir_is_empty(tmp_path):
    assert guard.main(["--offline", "--ruleset-dir", str(tmp_path)]) == 1
