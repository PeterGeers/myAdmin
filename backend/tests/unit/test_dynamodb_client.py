"""Unit tests for the S3 projection DynamoDB client factory.

Covers the fail-fast / no-dangerous-fallback discipline (S3 requirements R4.1):
the endpoint override is used ONLY when AWS_ENDPOINT_URL_DYNAMODB is set, and a
missing table/region var throws rather than silently defaulting.

Feature: s3-claims-and-projection
"""

from datetime import datetime, timezone
from urllib.parse import urlparse

import pytest

from services.dynamodb_client import (
    DynamoDBConfigError,
    get_dynamodb_resource,
    get_endpoint_url,
    get_projection_table,
    require_env,
)

# Env vars this module reads; cleared before each test for isolation.
_RELEVANT_VARS = (
    "GOVERNANCE_PROJECTION_TABLE",
    "AWS_ENDPOINT_URL_DYNAMODB",
    "AWS_REGION",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "GOVERNANCE_PROJECTION_AWS_PROFILE",
    "GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID",
    "GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY",
    "GOVERNANCE_PROJECTION_AWS_SESSION_TOKEN",
    "GOVERNANCE_PROJECTION_AWS_ROLE_ARN",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """Start every test from a clean slate for the projection env vars."""
    for name in _RELEVANT_VARS:
        monkeypatch.delenv(name, raising=False)
    yield


# --- require_env -----------------------------------------------------------


def test_require_env_present_returns_stripped_value(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "  eu-west-1  ")
    assert require_env("AWS_REGION") == "eu-west-1"


def test_require_env_missing_raises_config_error():
    with pytest.raises(DynamoDBConfigError):
        require_env("GOVERNANCE_PROJECTION_TABLE")


def test_require_env_blank_raises_config_error(monkeypatch):
    monkeypatch.setenv("GOVERNANCE_PROJECTION_TABLE", "   ")
    with pytest.raises(DynamoDBConfigError):
        require_env("GOVERNANCE_PROJECTION_TABLE")


# --- get_endpoint_url ------------------------------------------------------


def test_get_endpoint_url_unset_returns_none():
    # No AWS_ENDPOINT_URL_DYNAMODB -> None (boto3 will resolve real AWS).
    assert get_endpoint_url() is None


def test_get_endpoint_url_blank_returns_none(monkeypatch):
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", "   ")
    assert get_endpoint_url() is None


def test_get_endpoint_url_set_returns_stripped_value(monkeypatch):
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", " http://localhost:8000 ")
    assert get_endpoint_url() == "http://localhost:8000"


# --- get_dynamodb_resource -------------------------------------------------


def test_get_dynamodb_resource_missing_region_raises():
    # No AWS_REGION and no explicit region -> fail fast, no default.
    with pytest.raises(DynamoDBConfigError):
        get_dynamodb_resource()


def test_get_dynamodb_resource_local_endpoint_used_when_set(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", "http://localhost:8000")
    resource = get_dynamodb_resource()
    # boto3 records the configured endpoint on the underlying client.
    assert resource.meta.client.meta.endpoint_url == "http://localhost:8000"


def test_get_dynamodb_resource_no_local_endpoint_uses_real_aws(monkeypatch):
    # AWS_ENDPOINT_URL_DYNAMODB unset -> boto3 resolves the real AWS endpoint,
    # NOT a hardcoded localhost default (no dangerous fallback the other way).
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    resource = get_dynamodb_resource()
    endpoint = resource.meta.client.meta.endpoint_url
    # Parse + compare the HOST, not a substring of the whole URL: a substring
    # check (`"amazonaws.com" in endpoint`) would also accept a hostile host
    # like ``amazonaws.com.attacker.net`` and reject nothing that merely
    # contains "localhost" as a label.
    host = urlparse(endpoint).hostname or ""
    assert host != "localhost"
    assert host == "amazonaws.com" or host.endswith(".amazonaws.com")


def test_get_dynamodb_resource_region_override_bypasses_env(monkeypatch):
    # Explicit region works even with AWS_REGION unset.
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", "http://localhost:8000")
    resource = get_dynamodb_resource(region="us-east-1")
    assert resource.meta.client.meta.region_name == "us-east-1"


# --- get_projection_table --------------------------------------------------


def test_get_projection_table_missing_table_var_raises(monkeypatch):
    # Region present, but no table name -> fail fast (no defaulted table name).
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", "http://localhost:8000")
    with pytest.raises(DynamoDBConfigError):
        get_projection_table()


def test_get_projection_table_resolves_configured_name(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", "http://localhost:8000")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_TABLE", "test_governance_projection")
    table = get_projection_table()
    assert table.name == "test_governance_projection"


# --- data-account credential scoping (static keys / profile) ---------------
#
# Two-account deployments: the projection table lives in the DATA account while
# Cognito keeps the IDENTITY ambient creds. These tests pin the scoping precedence
# with a fake boto3 so we can assert exactly what ``resource(...)`` receives and
# whether a profile ``Session`` was built — without touching real AWS creds.


class _FakeBoto3:
    """Records ``Session(...)`` / ``resource(...)`` calls instead of calling AWS."""

    def __init__(self):
        self.session_calls = []
        self.resource_calls = []

    def Session(self, profile_name=None, **_):
        self.session_calls.append(profile_name)
        return self

    def resource(self, name, **kwargs):
        self.resource_calls.append((name, kwargs))
        return object()


def _install_fake_boto3(monkeypatch):
    """Swap the module-level ``boto3`` for a recorder; return it for assertions."""
    import services.dynamodb_client as client

    fake = _FakeBoto3()
    monkeypatch.setattr(client, "boto3", fake)
    return fake


def test_static_projection_creds_used_when_both_set(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID", "AKIADATA")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY", "secretdata")
    fake = _install_fake_boto3(monkeypatch)
    get_dynamodb_resource()
    _, kwargs = fake.resource_calls[-1]
    assert kwargs["aws_access_key_id"] == "AKIADATA"
    assert kwargs["aws_secret_access_key"] == "secretdata"
    assert "aws_session_token" not in kwargs
    # A full static pair does NOT build a profile Session.
    assert fake.session_calls == []


def test_static_projection_creds_include_session_token_when_set(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID", "AKIA")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY", "scrt")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_SESSION_TOKEN", "tok")
    fake = _install_fake_boto3(monkeypatch)
    get_dynamodb_resource()
    _, kwargs = fake.resource_calls[-1]
    assert kwargs["aws_session_token"] == "tok"


def test_static_projection_creds_inert_when_unset(monkeypatch):
    # Ambient path: neither static keys nor a profile -> unchanged behaviour.
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    fake = _install_fake_boto3(monkeypatch)
    get_dynamodb_resource()
    _, kwargs = fake.resource_calls[-1]
    assert "aws_access_key_id" not in kwargs
    assert "aws_secret_access_key" not in kwargs
    assert fake.session_calls == []


def test_partial_static_projection_creds_raises(monkeypatch):
    # Only half the pair -> ambiguous -> fail fast (never fall back to ambient).
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID", "AKIAONLY")
    with pytest.raises(DynamoDBConfigError):
        get_dynamodb_resource()


def test_projection_profile_used_when_no_static_creds(monkeypatch):
    # Docker-TEST design: a named data-account profile, no static keys.
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_PROFILE", "nonprofit-deploy")
    fake = _install_fake_boto3(monkeypatch)
    get_dynamodb_resource()
    assert fake.session_calls == ["nonprofit-deploy"]
    _, kwargs = fake.resource_calls[-1]
    assert "aws_access_key_id" not in kwargs


def test_static_projection_creds_take_precedence_over_profile(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_PROFILE", "nonprofit-deploy")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID", "AKIA")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY", "scrt")
    fake = _install_fake_boto3(monkeypatch)
    get_dynamodb_resource()
    assert fake.session_calls == []  # profile ignored when static keys win
    _, kwargs = fake.resource_calls[-1]
    assert kwargs["aws_access_key_id"] == "AKIA"


def test_static_projection_creds_ignored_on_local_endpoint(monkeypatch):
    # Emulator path: dummy local creds; the scoping vars must never leak here.
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", "http://localhost:8000")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID", "AKIA")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY", "scrt")
    fake = _install_fake_boto3(monkeypatch)
    get_dynamodb_resource()
    _, kwargs = fake.resource_calls[-1]
    assert kwargs["endpoint_url"] == "http://localhost:8000"
    assert kwargs["aws_access_key_id"] == "local"
    assert kwargs["aws_secret_access_key"] == "local"


# --- projection role assumption (Railway/Render data-account access) --------

_ROLE_ARN = "arn:aws:iam::506221081911:role/NonprofitDeployRole"


def test_role_arn_env_triggers_assume_role_session(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ROLE_ARN", _ROLE_ARN)
    import services.dynamodb_client as client

    seen = {}

    class _Session:
        def resource(self, name, **kwargs):
            seen["name"] = name
            seen["kwargs"] = kwargs
            return object()

    def _fake_assume_session(role_arn, region):
        seen["assumed"] = (role_arn, region)
        return _Session()

    monkeypatch.setattr(client, "_assume_role_session", _fake_assume_session)
    get_dynamodb_resource()
    assert seen["assumed"] == (_ROLE_ARN, "eu-west-1")
    assert seen["name"] == "dynamodb"
    assert seen["kwargs"]["region_name"] == "eu-west-1"
    assert "aws_access_key_id" not in seen["kwargs"]


def test_role_arn_ignored_on_local_endpoint(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("AWS_ENDPOINT_URL_DYNAMODB", "http://localhost:8000")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ROLE_ARN", _ROLE_ARN)
    import services.dynamodb_client as client

    def _boom(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("assume-role must not run on the emulator path")

    monkeypatch.setattr(client, "_assume_role_session", _boom)
    resource = get_dynamodb_resource()
    assert resource.meta.client.meta.endpoint_url == "http://localhost:8000"


def test_static_creds_take_precedence_over_role(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ROLE_ARN", _ROLE_ARN)
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID", "AKIA")
    monkeypatch.setenv("GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY", "scrt")
    import services.dynamodb_client as client

    def _boom(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("static keys must win over the role")

    monkeypatch.setattr(client, "_assume_role_session", _boom)
    fake = _install_fake_boto3(monkeypatch)
    get_dynamodb_resource()
    _, kwargs = fake.resource_calls[-1]
    assert kwargs["aws_access_key_id"] == "AKIA"


def test_assume_role_credentials_returns_refresh_metadata(monkeypatch):
    import botocore.session

    import services.dynamodb_client as client

    class _Sts:
        def assume_role(self, RoleArn, RoleSessionName):
            assert RoleArn == _ROLE_ARN
            assert RoleSessionName == client._ROLE_SESSION_NAME
            return {
                "Credentials": {
                    "AccessKeyId": "AKIAROLE",
                    "SecretAccessKey": "scrtrole",
                    "SessionToken": "tokrole",
                    "Expiration": datetime(2030, 1, 1, tzinfo=timezone.utc),
                }
            }

    class _Base:
        def create_client(self, name, region_name=None):
            assert name == "sts"
            assert region_name == "eu-west-1"
            return _Sts()

    monkeypatch.setattr(botocore.session, "get_session", lambda: _Base())
    creds = client._assume_role_credentials(_ROLE_ARN, "eu-west-1")
    assert creds["access_key"] == "AKIAROLE"
    assert creds["secret_key"] == "scrtrole"
    assert creds["token"] == "tokrole"
    expiry = datetime(2030, 1, 1, tzinfo=timezone.utc).isoformat()
    assert creds["expiry_time"] == expiry
