"""
Preservation tests for sam-members-stack-delete-failed
(.kiro/specs/sam-members-stack-delete-failed, task 2 / Property 2).

Baselines were observed on the UNFIXED files and are committed here as constants, so the
checks do not depend on git state. They must PASS before and after the fix:

  * template resource logical IDs -> types, Parameters keys, no AWS::DynamoDB::Table
  * SharedBucket BucketName / versioning / public access block
  * exact `run` bodies of the `SAM Build` and `SAM Deploy` steps in deploy-sam-members.yml
  * sha256 of deploy-sam-pretokengen.yml, deploy-frontend.yml, sam/members/samconfig.toml

The classifier property (updatable statuses and None pass) loads
scripts/check_stack_deployable.py.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**
"""

import hashlib
import importlib.util
import os

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.normpath(os.path.join(_HERE, "..", ".."))
_TEMPLATE_PATH = os.path.join(_REPO, "sam", "members", "template.yaml")
_WORKFLOW_DIR = os.path.join(_REPO, ".github", "workflows")
_WORKFLOW_PATH = os.path.join(_WORKFLOW_DIR, "deploy-sam-members.yml")
_SCRIPT_PATH = os.path.join(_REPO, "scripts", "check_stack_deployable.py")

BASELINE_RESOURCES = {
    "MembersLayer": "AWS::Serverless::LayerVersion",
    "MailSendDeadLetterQueue": "AWS::SQS::Queue",
    "MailSendQueue": "AWS::SQS::Queue",
    "MembersFunction": "AWS::Serverless::Function",
    "MailWorkerFunction": "AWS::Serverless::Function",
    "MailFeedbackFunction": "AWS::Serverless::Function",
    "MembersScheduleGroup": "AWS::Scheduler::ScheduleGroup",
    "MembersSchedulerTriggerFunction": "AWS::Serverless::Function",
    "MembersSchedulerExecutionRole": "AWS::IAM::Role",
    "SharedBucket": "AWS::S3::Bucket",
    "MembersMailFeedbackTopic": "AWS::SNS::Topic",
    "MembersMailFeedbackTopicPolicy": "AWS::SNS::TopicPolicy",
    "MembersSesConfigurationSet": "AWS::SES::ConfigurationSet",
    "MembersSesEventDestination": "AWS::SES::ConfigurationSetEventDestination",
    "MembersApi": "AWS::Serverless::Api",
    "MembersPublicApi": "AWS::Serverless::Api",
    "MembersPublicApiUsagePlan": "AWS::ApiGateway::UsagePlan",
    "MembersPublicFunction": "AWS::Serverless::Function",
}

BASELINE_PARAMETERS = [
    "MembersTableName",
    "GovernanceProjectionTableName",
    "Region",
    "SharedBucketName",
    "Stage",
    "CognitoUserPoolArn",
    "DynamoDbEndpointUrl",
    "CognitoPoolKeys",
    "MyAdminCognitoIssuer",
    "MyAdminCognitoJwksUri",
    "MyAdminCognitoClientId",
    "MyAdminCognitoPoolLabel",
    "OpenRouterApiKey",
    "MembersAiModel",
    "MailSenderDomain",
    "SesConfigurationSet",
    "MailFeedbackTopicName",
    "MailSendQueueName",
    "MailWorkerMaxConcurrency",
    "SchedulerGroupName",
    "PublicFormAllowedOrigins",
    "PublicFormApex",
    "PublicApiThrottleRateLimit",
    "PublicApiThrottleBurstLimit",
    "LandingPagesBucket",
    "CloudFrontPublicPagesDistributionId",
]

BASELINE_SAM_BUILD_RUN = "sam build"

BASELINE_SAM_DEPLOY_RUN = (
    'CONFIG_ENV="${{ steps.env.outputs.config_env }}"\n'
    'if [ -n "$OPENROUTER_API_KEY" ]; then\n'
    "  # Read samconfig's parameter_overrides for this env (one Key=Val per line) via a\n"
    "  # single `python3 -c` (no heredoc — avoids YAML/Python indentation pitfalls). stdlib\n"
    "  # tomllib ships with the Python 3.11 set up above.\n"
    "  mapfile -t SAMCONFIG_PARAMS < <(python3 -c 'import sys,tomllib; env=sys.argv[1]; "
    'cfg=tomllib.load(open("samconfig.toml","rb")); [print(kv) for kv in '
    'cfg[env]["deploy"]["parameters"]["parameter_overrides"]]\' "$CONFIG_ENV")\n'
    "  # Pass the full samconfig set PLUS the secret as separate argv items (the secret is\n"
    "  # never interpolated into the shell command string, so it is not echoed in the log).\n"
    '  sam deploy --config-env "$CONFIG_ENV" --no-confirm-changeset --no-fail-on-empty-changeset \\\n'
    '    --parameter-overrides "${SAMCONFIG_PARAMS[@]}" "OpenRouterApiKey=$OPENROUTER_API_KEY"\n'
    "else\n"
    '  sam deploy --config-env "$CONFIG_ENV" --no-confirm-changeset --no-fail-on-empty-changeset\n'
    "fi\n"
)

BASELINE_SHA256 = {
    # updated 2026-12-09 for the intentional pre-deploy closure assertion (the
    # PreTokenGen layer must carry the handler closure before it becomes the login
    # path; a missing module broke TEST login on 2026-12-09).
    os.path.join(_WORKFLOW_DIR, "deploy-sam-pretokengen.yml"): (
        "1ef069917ac9f095901e58880413f16682a2247e37a6c89079762a69c9d9e017"
    ),
    # updated 2026-11-28 for the intentional prod Members API URL change
    # (22x6z55301 -> 26tpgyswgg) after the prod sam-members stack re-creation.
    os.path.join(_WORKFLOW_DIR, "deploy-frontend.yml"): (
        "555a1bd7f02c816f21e0628a708b879933b4436873a951b6dd9af26307bd6996"
    ),
    os.path.join(_REPO, "sam", "members", "samconfig.toml"): (
        "d3ce4ba9f05305fcebc0fd4a2b2e05e5a87fc9c867d47d097f7f1c32a90f9779"
    ),
}

UPDATABLE_STATUSES = [
    "CREATE_COMPLETE",
    "UPDATE_COMPLETE",
    "UPDATE_ROLLBACK_COMPLETE",
    "IMPORT_COMPLETE",
    "IMPORT_ROLLBACK_COMPLETE",
]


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


# -----------------------------------------------------------------------------
# Template preservation
# -----------------------------------------------------------------------------


def test_template_resource_ids_and_types_unchanged(template):
    actual = {k: v["Type"] for k, v in template["Resources"].items()}
    assert actual == BASELINE_RESOURCES


def test_template_parameter_keys_unchanged(template):
    assert list(template["Parameters"].keys()) == BASELINE_PARAMETERS


def test_template_has_no_dynamodb_table(template):
    types = [v["Type"] for v in template["Resources"].values()]
    assert "AWS::DynamoDB::Table" not in types


def test_shared_bucket_properties_intact(template):
    props = template["Resources"]["SharedBucket"]["Properties"]
    name = props["BucketName"]
    assert isinstance(name, _CfnTag) and name.tag == "Ref"
    assert name.value == "SharedBucketName"
    assert props["VersioningConfiguration"] == {"Status": "Enabled"}
    assert props["PublicAccessBlockConfiguration"] == {
        "BlockPublicAcls": True,
        "BlockPublicPolicy": True,
        "IgnorePublicAcls": True,
        "RestrictPublicBuckets": True,
    }


# -----------------------------------------------------------------------------
# Workflow / other-file preservation
# -----------------------------------------------------------------------------


def _step_run(workflow, name):
    for s in workflow["jobs"]["build-and-deploy"]["steps"]:
        if s.get("name") == name:
            return s["run"]
    raise AssertionError(f"step {name!r} not found")


def test_sam_build_run_body_unchanged(workflow):
    assert _step_run(workflow, "SAM Build") == BASELINE_SAM_BUILD_RUN


def test_sam_deploy_run_body_unchanged(workflow):
    assert _step_run(workflow, "SAM Deploy") == BASELINE_SAM_DEPLOY_RUN


@pytest.mark.parametrize(
    "path", sorted(BASELINE_SHA256), ids=lambda p: os.path.basename(p)
)
def test_untouched_files_match_baseline_hash(path):
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    assert digest == BASELINE_SHA256[path], f"{os.path.basename(path)} was modified"


# -----------------------------------------------------------------------------
# Classifier: updatable statuses and None pass (applies after the fix)
# -----------------------------------------------------------------------------


def _load_guard():
    spec = importlib.util.spec_from_file_location(
        "check_stack_deployable", _SCRIPT_PATH
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _classify(guard, status, stack):
    """Call classify(status, stack), falling back to classify(status)."""
    try:
        return guard.classify(status, stack)
    except TypeError:
        return guard.classify(status)


@settings(max_examples=50, deadline=None)
@given(
    status=st.sampled_from(UPDATABLE_STATUSES + [None]),
    stack=st.from_regex(r"[A-Za-z][A-Za-z0-9-]{0,30}", fullmatch=True),
)
def test_classify_passes_updatable_and_missing_stack(status, stack):
    guard = _load_guard()
    ok, _message = _classify(guard, status, stack)
    assert ok is True
