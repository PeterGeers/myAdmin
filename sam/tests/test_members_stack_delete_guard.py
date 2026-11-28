"""
Bug-condition exploration tests for sam-members-stack-delete-failed
(.kiro/specs/sam-members-stack-delete-failed, task 1 / Property 1).

The prod stack `sam-members` sat in DELETE_FAILED because `SharedBucket` had no
DeletionPolicy and the deploy workflow never read the stack status. These tests encode
the EXPECTED behavior, so they FAIL on the unfixed artifacts and pass after the fix:

  * `SharedBucket` declares DeletionPolicy and UpdateReplacePolicy `Retain`.
  * `deploy-sam-members.yml` runs `check_stack_deployable.py` in `build-and-deploy`,
    before both `SAM Build` and `SAM Deploy`.
  * `scripts/check_stack_deployable.py::classify(status)` blocks every non-updatable
    status with a message naming the stack, the status and the runbook; DELETE_FAILED adds
    an owner warning; an unknown status fails safe (blocked).

**Validates: Requirements 1.1, 1.2, 1.3, 2.2, 2.3**
"""

import importlib.util
import os

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.normpath(os.path.join(_HERE, "..", ".."))
_TEMPLATE_PATH = os.path.join(_REPO, "sam", "members", "template.yaml")
_WORKFLOW_PATH = os.path.join(_REPO, ".github", "workflows", "deploy-sam-members.yml")
_SCRIPT_PATH = os.path.join(_REPO, "scripts", "check_stack_deployable.py")

BLOCKED_STATUSES = [
    "DELETE_FAILED",
    "DELETE_IN_PROGRESS",
    "ROLLBACK_COMPLETE",
    "CREATE_FAILED",
    "ROLLBACK_FAILED",
    "UPDATE_ROLLBACK_FAILED",
]
UPDATABLE_STATUSES = {
    "CREATE_COMPLETE",
    "UPDATE_COMPLETE",
    "UPDATE_ROLLBACK_COMPLETE",
    "IMPORT_COMPLETE",
    "IMPORT_ROLLBACK_COMPLETE",
}
RUNBOOK = "sam-members-stack-recovery.md"


class _CfnTag:
    def __init__(self, tag, value):
        self.tag = tag
        self.value = value


class _CfnLoader(yaml.SafeLoader):
    """SafeLoader that tolerates CloudFormation intrinsic tags."""


def _cfn_multi_constructor(loader, tag_suffix, node):
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node)
    else:
        value = loader.construct_mapping(node)
    return _CfnTag(tag_suffix, value)


_CfnLoader.add_multi_constructor("!", _cfn_multi_constructor)


@pytest.fixture(scope="module")
def template() -> dict:
    with open(_TEMPLATE_PATH, "rb") as fh:
        return yaml.load(fh, Loader=_CfnLoader)


@pytest.fixture(scope="module")
def workflow() -> dict:
    with open(_WORKFLOW_PATH, "rb") as fh:
        return yaml.safe_load(fh)


def _load_guard():
    assert os.path.exists(_SCRIPT_PATH), (
        "scripts/check_stack_deployable.py does not exist"
    )
    spec = importlib.util.spec_from_file_location(
        "check_stack_deployable", _SCRIPT_PATH
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _classify(status, stack="sam-members"):
    """Call classify(status), tolerating an optional stack-name parameter."""
    guard = _load_guard()
    try:
        return guard.classify(status, stack)
    except TypeError:
        return guard.classify(status)


# -----------------------------------------------------------------------------
# Template: SharedBucket is retained
# -----------------------------------------------------------------------------


def test_shared_bucket_deletion_policy_is_retain(template):
    bucket = template["Resources"]["SharedBucket"]
    assert bucket.get("DeletionPolicy") == "Retain", (
        "SharedBucket has no DeletionPolicy: Retain"
    )


def test_shared_bucket_update_replace_policy_is_retain(template):
    bucket = template["Resources"]["SharedBucket"]
    assert bucket.get("UpdateReplacePolicy") == "Retain", (
        "SharedBucket has no UpdateReplacePolicy: Retain"
    )


# -----------------------------------------------------------------------------
# Workflow: status guard precedes SAM Build and SAM Deploy
# -----------------------------------------------------------------------------


def _steps(workflow) -> list:
    return workflow["jobs"]["build-and-deploy"]["steps"]


def _index_by_name(steps, name):
    for i, s in enumerate(steps):
        if s.get("name") == name:
            return i
    raise AssertionError(f"step {name!r} not found")


def test_workflow_has_stack_guard_step_before_build_and_deploy(workflow):
    steps = _steps(workflow)
    guard_idx = [
        i
        for i, s in enumerate(steps)
        if "check_stack_deployable.py" in s.get("run", "")
    ]
    assert guard_idx, (
        "no step runs check_stack_deployable.py in build-and-deploy "
        "(workflow goes from OIDC login straight to SAM Build)"
    )
    assert guard_idx[0] < _index_by_name(steps, "SAM Build")
    assert guard_idx[0] < _index_by_name(steps, "SAM Deploy")


def test_workflow_installs_boto3_before_stack_guard(workflow):
    """Run 46197771082: the runner's setup-python has no boto3, so the guard failed
    with "No module named 'boto3'". boto3 must be pip-installed in the guard step's
    run or an earlier step of the same job."""
    steps = _steps(workflow)
    guard_idx = next(
        i for i, s in enumerate(steps) if "check_stack_deployable.py" in s.get("run", "")
    )
    install_idx = [
        i
        for i, s in enumerate(steps[: guard_idx + 1])
        if "pip install" in s.get("run", "") and "boto3" in s.get("run", "")
    ]
    assert install_idx, "boto3 is not pip-installed before the stack-deployable guard"
    if install_idx[0] == guard_idx:
        run = steps[guard_idx]["run"]
        assert run.index("boto3") < run.index("check_stack_deployable.py")


# -----------------------------------------------------------------------------
# Classifier: blocked statuses, message content, fail-safe
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("status", BLOCKED_STATUSES)
def test_classify_blocks_status_with_actionable_message(status):
    ok, message = _classify(status)
    assert ok is False
    assert "sam-members" in message
    assert status in message
    assert RUNBOOK in message


def test_classify_delete_failed_adds_owner_warning():
    ok, message = _classify("DELETE_FAILED")
    assert ok is False
    assert "owner" in message.lower()
    assert "tenant data" in message.lower()


def test_classify_unknown_status_fails_safe():
    ok, _ = _classify("SOME_FUTURE_STATUS")
    assert ok is False


@settings(max_examples=50, deadline=None)
@given(
    status=st.text(min_size=1, max_size=40).filter(
        lambda s: s not in UPDATABLE_STATUSES
    ),
    stack=st.from_regex(r"[A-Za-z][A-Za-z0-9-]{0,30}", fullmatch=True),
)
def test_classify_blocks_any_non_updatable_status_and_names_stack(status, stack):
    ok, message = _classify(status, stack)
    assert ok is False
    assert stack in message
    assert status in message
