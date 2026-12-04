"""Unit tests for the Members stack pre-deploy check (``scripts/check_stack_deployable.py``).

Covers status classification, message content, ``main`` with a stubbed CloudFormation client,
and stack-name resolution against the real ``sam/members/samconfig.toml``.

Validates: spec sam-members-stack-delete-failed task 3.2
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import pytest
from check_stack_deployable import (
    RUNBOOK,
    UPDATABLE_STATUSES,
    classify,
    main,
    resolve_stack_name,
)
from hypothesis import given
from hypothesis import strategies as st

SAMCONFIG = _REPO_ROOT / "sam" / "members" / "samconfig.toml"

BLOCKED_STATUSES = [
    "DELETE_FAILED",
    "DELETE_IN_PROGRESS",
    "DELETE_COMPLETE",
    "CREATE_FAILED",
    "CREATE_IN_PROGRESS",
    "ROLLBACK_COMPLETE",
    "ROLLBACK_FAILED",
    "ROLLBACK_IN_PROGRESS",
    "UPDATE_IN_PROGRESS",
    "UPDATE_ROLLBACK_FAILED",
    "UPDATE_ROLLBACK_IN_PROGRESS",
    "UPDATE_COMPLETE_CLEANUP_IN_PROGRESS",
    "UPDATE_ROLLBACK_COMPLETE_CLEANUP_IN_PROGRESS",
    "REVIEW_IN_PROGRESS",
]


class FakeClientError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.response = {"Error": {"Code": code, "Message": message}}


class FakeClient:
    def __init__(self, status=None, error=None):
        self.status = status
        self.error = error
        self.calls = []

    def describe_stacks(self, StackName):
        self.calls.append(StackName)
        if self.error:
            raise self.error
        return {"Stacks": [{"StackName": StackName, "StackStatus": self.status}]}


# --- classify ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", sorted(UPDATABLE_STATUSES))
def test_updatable_statuses_pass(status):
    ok, msg = classify(status, "sam-members")
    assert ok is True
    assert status in msg


@pytest.mark.parametrize("status", BLOCKED_STATUSES)
def test_blocked_statuses_fail(status):
    ok, _ = classify(status, "sam-members")
    assert ok is False


def test_none_means_first_deploy_and_passes():
    ok, msg = classify(None, "sam-members")
    assert ok is True
    assert "does not exist" in msg


def test_unknown_status_fails_safe():
    ok, _ = classify("SOME_NEW_AWS_STATE", "sam-members")
    assert ok is False


# --- message content --------------------------------------------------------------------


def test_blocked_message_has_name_status_and_runbook():
    _, msg = classify("ROLLBACK_COMPLETE", "test-sam-members")
    assert "test-sam-members" in msg
    assert "ROLLBACK_COMPLETE" in msg
    assert RUNBOOK in msg
    assert "owner" not in msg


def test_delete_failed_message_has_owner_warning():
    _, msg = classify("DELETE_FAILED", "sam-members")
    assert "DELETE_FAILED" in msg
    assert RUNBOOK in msg
    assert "owner" in msg
    assert "tenant data" in msg


# --- main -------------------------------------------------------------------------------


def _args(env="prod"):
    return ["--env", env, "--samconfig", str(SAMCONFIG)]


def test_main_existing_updatable_stack_returns_zero(capsys):
    client = FakeClient(status="UPDATE_COMPLETE")
    assert main(_args("prod"), client=client) == 0
    assert client.calls == ["sam-members"]
    assert "UPDATE_COMPLETE" in capsys.readouterr().out


def test_main_blocked_stack_returns_nonzero(capsys):
    client = FakeClient(status="DELETE_FAILED")
    assert main(_args("test"), client=client) == 1
    err = capsys.readouterr().err
    assert "test-sam-members" in err
    assert RUNBOOK in err


def test_main_missing_stack_passes(capsys):
    err = FakeClientError("ValidationError", "Stack with id sam-members does not exist")
    assert main(_args("prod"), client=FakeClient(error=err)) == 0
    assert "does not exist" in capsys.readouterr().out


def test_main_other_validation_error_fails(capsys):
    err = FakeClientError("ValidationError", "something else is wrong")
    assert main(_args("prod"), client=FakeClient(error=err)) == 1
    assert "Stack check failed" in capsys.readouterr().err


def test_main_other_client_error_fails(capsys):
    err = FakeClientError("AccessDenied", "not authorized")
    assert main(_args("prod"), client=FakeClient(error=err)) == 1
    assert "Stack check failed" in capsys.readouterr().err


def test_main_unknown_env_fails(capsys):
    assert main(_args("nope"), client=FakeClient(status="UPDATE_COMPLETE")) == 1


# --- stack name resolution --------------------------------------------------------------


@pytest.mark.parametrize(
    "env,expected", [("test", "test-sam-members"), ("prod", "sam-members")]
)
def test_resolve_stack_name_matches_samconfig(env, expected):
    assert resolve_stack_name(env, str(SAMCONFIG)) == expected
    assert f'stack_name = "{expected}"' in SAMCONFIG.read_text()


# --- properties -------------------------------------------------------------------------


@given(st.text(min_size=1).filter(lambda s: s not in UPDATABLE_STATUSES))
def test_property_any_non_updatable_status_is_blocked(status):
    ok, _ = classify(status, "sam-members")
    assert ok is False


@given(
    st.text(min_size=1, max_size=40),
    st.text(min_size=1).filter(lambda s: s not in UPDATABLE_STATUSES),
)
def test_property_blocked_message_contains_stack_name_and_status(name, status):
    ok, msg = classify(status, name)
    assert ok is False
    assert name in msg
    assert status in msg
