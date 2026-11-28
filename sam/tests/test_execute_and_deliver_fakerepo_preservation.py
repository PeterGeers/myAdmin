"""
Preservation property for the ``FakeRepo.create_mail_run`` test double
(spec ``sam-stale-tests-after-code-changes``, task 2).

**Property 2: Preservation** - for any call that does NOT pass ``requester_sub``, the fake's
behavior is the same before and after the Group 1 fix (task 3.1, which only adds an optional
``requester_sub=None`` keyword). The reference model below is the behavior OBSERVED on the
unfixed fake:

- the first create for ``(tenant_id, run_id)`` returns a run dict with exactly the caller's
  ``tenant_id`` / ``run_id`` / ``mode`` / ``triggered_by`` / ``recipient_count``, ``status``
  ``"queued"`` and zero ``sent`` / ``failed`` tallies, and stores it under that key;
- a second create for the same key is a no-op that returns the stored run unchanged.

The only tolerated difference after task 3.1 is an added ``requester_sub`` key whose value is
``None`` (the default when the caller omits it). Every pre-existing key must keep its value.

**Validates: Requirements 3.1**
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from sam.tests.test_execute_and_deliver_service import FakeRepo

# Keys and values the unfixed fake records for a fresh run (observed baseline).
_BASELINE_KEYS = {
    "tenant_id",
    "run_id",
    "mode",
    "triggered_by",
    "recipient_count",
    "status",
    "sent",
    "failed",
}
# Optional key the fixed fake may add; when the caller omits it, it must be None.
_ALLOWED_NEW_KEYS = {"requester_sub"}

_ids = st.text(
    alphabet=st.characters(min_codepoint=33, max_codepoint=126), min_size=1, max_size=12
)
_call = st.fixed_dictionaries(
    {
        "tenant_id": _ids,
        "run_id": _ids,
        "mode": st.sampled_from(["per_recipient", "to_fixed"]),
        "triggered_by": st.one_of(st.none(), _ids),
        "recipient_count": st.integers(min_value=0, max_value=10_000),
    }
)


def _expected_run(call: dict) -> dict:
    return {
        "tenant_id": call["tenant_id"],
        "run_id": call["run_id"],
        "mode": call["mode"],
        "triggered_by": call["triggered_by"],
        "recipient_count": call["recipient_count"],
        "status": "queued",
        "sent": 0,
        "failed": 0,
    }


def _assert_matches_baseline(run: dict, expected: dict) -> None:
    extra = set(run) - _BASELINE_KEYS
    assert extra <= _ALLOWED_NEW_KEYS, f"unexpected keys on recorded run: {extra}"
    for key in extra:
        assert run[key] is None, f"{key} must default to None when not passed"
    assert {k: run[k] for k in _BASELINE_KEYS} == expected


def _create(repo: FakeRepo, call: dict) -> dict:
    return repo.create_mail_run(
        call["tenant_id"],
        call["run_id"],
        mode=call["mode"],
        triggered_by=call["triggered_by"],
        recipient_count=call["recipient_count"],
    )


@settings(max_examples=200, deadline=None)
@given(calls=st.lists(_call, min_size=1, max_size=15))
def test_create_mail_run_without_requester_sub_matches_baseline(calls):
    repo = FakeRepo()
    model: dict[tuple, dict] = {}

    for call in calls:
        key = (call["tenant_id"], call["run_id"])
        first = key not in model
        if first:
            model[key] = _expected_run(call)

        result = _create(repo, call)

        # First create builds the run from this call; a repeat is an idempotent no-op that
        # returns the originally stored run (later mode/count arguments are ignored).
        _assert_matches_baseline(result, model[key])
        assert result is repo.mail_runs[key]

    assert set(repo.mail_runs) == set(model)
    for key, run in repo.mail_runs.items():
        _assert_matches_baseline(run, model[key])
