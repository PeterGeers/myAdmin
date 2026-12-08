"""DynamoDB client factory for the S3 tenant-governance projection.

S3 (`s3-claims-and-projection`) builds a one-directional MySQL->DynamoDB
projection (design.md D3). This module is the single place the projection's
DynamoDB client is constructed. It exists so the fail-fast / no-dangerous-
fallback discipline (requirements R4.1) is enforced in *one* place rather than
scattered across every caller.

Two independent guardrails (R4.1):

1. **Endpoint override only when explicitly set.** The client points at a local
   DynamoDB (the Phase 0 / T0 `dynamodb-local` container) **only when
   ``AWS_ENDPOINT_URL_DYNAMODB`` is set**. When it is unset, boto3 resolves the
   real AWS endpoint as normal. There is no hardcoded ``http://localhost:8000``
   default that could accidentally be shipped, and no silent fallback that could
   point projection work at production. The switch is the presence of the env
   var, nothing else.

2. **Required config throws, never defaults.** The projection table name and
   region are resolved via :func:`require_env`, which raises
   :class:`DynamoDBConfigError` on a missing/blank value. A missing table var is
   a misconfiguration, never a silently-defaulted table name that could read or
   clobber the wrong table.

Boto3 itself already honours ``AWS_ENDPOINT_URL_DYNAMODB`` when resolving
endpoints, but relying on that alone would still let a *missing* var fall
through to real AWS with no signal. Passing the endpoint explicitly (only when
present) plus fail-fast on the table/region keeps the two concerns separate and
auditable.
"""

from __future__ import annotations

import os

import boto3

# The projection table name env var (design.md D3 / R5.4). The value carries the
# environment prefix itself (e.g. ``test_governance_projection`` in test/dev),
# so this module does not synthesize a prefix — it just refuses to guess a name.
PROJECTION_TABLE_ENV_VAR = "GOVERNANCE_PROJECTION_TABLE"

# The endpoint-override env var. When set (and only when set), the DynamoDB
# client talks to that endpoint instead of real AWS. This is the *sole* trigger
# for local/offline DynamoDB — there is no other default.
ENDPOINT_URL_ENV_VAR = "AWS_ENDPOINT_URL_DYNAMODB"

# Region env var. boto3 needs a region even for DynamoDB Local; we require it
# explicitly rather than defaulting so misconfiguration fails loudly.
REGION_ENV_VAR = "AWS_REGION"

# OPTIONAL projection-only AWS profile. The governance projection table lives in the
# DATA account (nonprofit-deploy), while OTHER services in the same process (notably
# Cognito user-pool admin) live in the IDENTITY account. A container-wide AWS_PROFILE
# would force Cognito at the data account too (ResourceNotFoundException: user pool
# does not exist). So the data-account profile is scoped to THIS client ONLY, via a
# dedicated var: when set, the projection resource is built from a boto3 Session for
# that profile; every other client keeps the process-default (identity-account) creds.
# Unset => use the ambient default chain (local emulator / single-account dev).
PROJECTION_AWS_PROFILE_ENV_VAR = "GOVERNANCE_PROJECTION_AWS_PROFILE"

# OPTIONAL projection-only STATIC credentials — the headed-key equivalent of the
# profile var above. On hosts with no ``~/.aws`` profile file to resolve (e.g. a
# Railway/Render container whose process-default keys belong to the IDENTITY
# account, needed for Cognito), the data-account (``governance_projection``) client
# cannot use ``GOVERNANCE_PROJECTION_AWS_PROFILE``. These vars let the projection
# client authenticate as the DATA account while every other client (Cognito, ...)
# keeps the ambient identity credentials — the same scoping intent as the profile
# var, but supplyable via plain env vars. Set BOTH the key id and the secret; the
# session token is only needed for temporary (STS) credentials. Unset by default,
# so the ambient/profile behaviour is byte-for-byte unchanged.
PROJECTION_ACCESS_KEY_ENV_VAR = "GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID"
PROJECTION_SECRET_KEY_ENV_VAR = "GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY"
PROJECTION_SESSION_TOKEN_ENV_VAR = "GOVERNANCE_PROJECTION_AWS_SESSION_TOKEN"

# OPTIONAL projection-only ROLE to assume with the ambient (identity) credentials.
# Use on hosts that cannot mount a ``~/.aws`` profile file (Railway/Render) but
# where the ambient identity is allowed to ``sts:AssumeRole`` into the DATA-account
# role that owns the projection table (``NonprofitDeployRole``). The projection
# client then authenticates as that role with REFRESHABLE temporary credentials
# (auto-renewed, so a long-lived holder never wedges on expired tokens), while
# every other client keeps the ambient identity creds. Unset by default -> the
# ambient/profile behaviour is unchanged.
PROJECTION_ROLE_ARN_ENV_VAR = "GOVERNANCE_PROJECTION_AWS_ROLE_ARN"

#: Role session name used when assuming the projection role (literal, no secrets).
_ROLE_SESSION_NAME = "myadmin-governance-projection"


class DynamoDBConfigError(RuntimeError):
    """A required DynamoDB projection env var is missing or blank.

    Raised instead of substituting a default, so nothing can silently point the
    projection at the wrong table or at production (R4.1, no dangerous
    fallback).
    """


def require_env(name: str) -> str:
    """Return a required env var's value, or raise if missing/blank.

    No default is ever substituted (no-dangerous-fallbacks guardrail, R4.1).

    Args:
        name: Environment variable name.

    Returns:
        The stripped, non-empty value.

    Raises:
        DynamoDBConfigError: The variable is unset or blank.
    """
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        raise DynamoDBConfigError(
            f"Required DynamoDB projection env var '{name}' is missing or blank. "
            f"There is no default fallback (S3 R4.1): a missing table/region var "
            f"must fail loudly rather than silently point at the wrong table or "
            f"at production."
        )
    return value.strip()


def _optional_env(name: str) -> str | None:
    """Return an optional env var's stripped value, or ``None`` when unset/blank.

    Unlike :func:`require_env`, this never raises: an unset optional var simply
    leaves the corresponding behaviour at its default (ambient credential chain /
    named profile). A blank value is treated as unset.
    """
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return None
    return value.strip()


def get_endpoint_url() -> str | None:
    """Return the DynamoDB endpoint override, or ``None`` when unset.

    The override is used **only when ``AWS_ENDPOINT_URL_DYNAMODB`` is set** — the
    single switch that points the client at the local ``dynamodb-local``
    container (T0). When unset, this returns ``None`` and boto3 resolves the
    real AWS endpoint. A blank value is treated as unset.

    Returns:
        The endpoint URL string, or ``None`` if not configured.
    """
    value = os.environ.get(ENDPOINT_URL_ENV_VAR)
    if value is None or value.strip() == "":
        return None
    return value.strip()


def _assume_role_credentials(role_arn: str, region: str) -> dict[str, str]:
    """Assume ``role_arn`` with the ambient creds; return refresh metadata.

    Issues one ``sts:AssumeRole`` and returns the
    :class:`botocore.credentials.RefreshableCredentials` metadata shape
    (``access_key`` / ``secret_key`` / ``token`` / ``expiry_time``). The ambient
    (identity) credential chain supplies the base identity — the exact mechanism the
    local ``nonprofit-deploy`` profile uses (``source_profile`` + ``role_arn``).
    """
    import botocore.session

    sts = botocore.session.get_session().create_client("sts", region_name=region)
    creds = sts.assume_role(RoleArn=role_arn, RoleSessionName=_ROLE_SESSION_NAME)[
        "Credentials"
    ]
    return {
        "access_key": creds["AccessKeyId"],
        "secret_key": creds["SecretAccessKey"],
        "token": creds["SessionToken"],
        "expiry_time": creds["Expiration"].isoformat(),
    }


def _assume_role_session(role_arn: str, region: str):
    """Return a boto3 Session that assumes ``role_arn`` with auto-refresh.

    Uses :class:`botocore.credentials.RefreshableCredentials`, so a long-lived
    holder (the process-wide ``ProjectionSync``) keeps re-assuming the role before
    the temporary credentials expire — no stale-credential wedge after ~1 hour.
    """
    import botocore.session
    from botocore.credentials import RefreshableCredentials

    refreshable = RefreshableCredentials.create_from_metadata(
        metadata=_assume_role_credentials(role_arn, region),
        refresh_using=lambda: _assume_role_credentials(role_arn, region),
        method="sts-assume-role",
    )
    scoped = botocore.session.get_session()
    scoped._credentials = refreshable
    return boto3.Session(botocore_session=scoped)


def get_dynamodb_resource(*, region: str | None = None):
    """Build a boto3 DynamoDB *resource* for the projection.

    Points at the local ``dynamodb-local`` endpoint only when
    ``AWS_ENDPOINT_URL_DYNAMODB`` is set; otherwise talks to real AWS via the
    normal boto3 resolution. The region is required (via env) unless passed
    explicitly.

    **Data-account credential scoping (two-account deployments).** The governance
    projection table lives in the DATA account while other clients in the same
    process (Cognito user-pool admin) live in the IDENTITY account. The projection
    client can authenticate separately, in this precedence order, applied on the
    REAL-AWS path only (endpoint override UNSET):

    1. ``GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID`` +
       ``GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY`` (+ optional
       ``GOVERNANCE_PROJECTION_AWS_SESSION_TOKEN``) — dedicated **static** keys.
    2. ``GOVERNANCE_PROJECTION_AWS_ROLE_ARN`` — assume that role with the ambient
       (identity) credentials and use REFRESHABLE temporary creds. This is the
       Railway/Render path (it is the static-key-free twin of the local
       ``nonprofit-deploy`` profile, which is itself a role assumption); the
       caller must be allowed to ``sts:AssumeRole`` on it.
    3. ``GOVERNANCE_PROJECTION_AWS_PROFILE`` — a named boto3 profile resolved from a
       mounted ``~/.aws`` (the local Docker TEST design).
    4. Otherwise the ambient credential chain (unchanged default).
       Precedence is static keys > role ARN > profile > ambient.

    Setting only one half of the static pair is a misconfiguration and raises
    :class:`DynamoDBConfigError` rather than silently falling back to (wrong-account)
    ambient creds. When the local endpoint override is set, the emulator's dummy
    credentials are used and the scoping vars are ignored.

    Args:
        region: Optional region override. If omitted, ``AWS_REGION`` is required.

    Returns:
        A ``boto3.resources.factory.dynamodb.ServiceResource``.

    Raises:
        DynamoDBConfigError: The region is neither passed nor set in the env.
    """
    resolved_region = region or require_env(REGION_ENV_VAR)
    endpoint_url = get_endpoint_url()

    # Scope the DATA-account profile to this client only (see
    # PROJECTION_AWS_PROFILE_ENV_VAR). When set — and NOT using the local emulator —
    # build the resource from a boto3 Session bound to that profile, so the
    # projection targets the data account while the rest of the process (Cognito,
    # etc.) keeps the identity-account default credentials. When unset, use the
    # default session (ambient chain) exactly as before.
    projection_profile = _optional_env(PROJECTION_AWS_PROFILE_ENV_VAR)
    projection_access_key = _optional_env(PROJECTION_ACCESS_KEY_ENV_VAR)
    projection_secret_key = _optional_env(PROJECTION_SECRET_KEY_ENV_VAR)
    projection_session_token = _optional_env(PROJECTION_SESSION_TOKEN_ENV_VAR)
    projection_role_arn = _optional_env(PROJECTION_ROLE_ARN_ENV_VAR)

    # A half-configured static pair is ambiguous: fail fast instead of silently
    # falling back to the (wrong-account) ambient creds.
    if (projection_access_key is None) != (projection_secret_key is None):
        raise DynamoDBConfigError(
            "Set BOTH GOVERNANCE_PROJECTION_AWS_ACCESS_KEY_ID and "
            "GOVERNANCE_PROJECTION_AWS_SECRET_ACCESS_KEY (or neither) — a partial "
            "static projection credential pair is ambiguous and must not fall back "
            "to the ambient credential chain (S3 R4.1)."
        )

    # Dedicated static keys apply only to the real-AWS path and take precedence
    # over a named profile (a profile is unresolvable on hosts without ~/.aws).
    use_static_creds = (
        endpoint_url is None
        and projection_access_key is not None
        and projection_secret_key is not None
    )

    # Dedicated static keys win over a role, which wins over a named profile; the
    # ambient chain is the fallback. All scoping is real-AWS only.
    use_role = (
        endpoint_url is None
        and not use_static_creds
        and projection_role_arn is not None
    )
    if use_role:
        session = _assume_role_session(projection_role_arn, resolved_region)
    elif projection_profile and endpoint_url is None and not use_static_creds:
        session = boto3.Session(profile_name=projection_profile)
    else:
        session = boto3

    kwargs = {"region_name": resolved_region}
    if use_static_creds:
        kwargs["aws_access_key_id"] = projection_access_key
        kwargs["aws_secret_access_key"] = projection_secret_key
        if projection_session_token is not None:
            kwargs["aws_session_token"] = projection_session_token
    if endpoint_url is not None:
        # Local / offline path: talk to the dynamodb-local container. Dummy
        # credentials keep boto3 happy against the emulator; when unset boto3
        # uses the ambient AWS credential chain against real AWS. These dummy
        # values are applied ONLY when an endpoint override is present, so they
        # can never leak onto a real-AWS call.
        kwargs["endpoint_url"] = endpoint_url
        kwargs.setdefault(
            "aws_access_key_id", os.environ.get("AWS_ACCESS_KEY_ID", "local")
        )
        kwargs.setdefault(
            "aws_secret_access_key",
            os.environ.get("AWS_SECRET_ACCESS_KEY", "local"),
        )

    return session.resource("dynamodb", **kwargs)


def get_projection_table(*, region: str | None = None):
    """Return the boto3 Table handle for the governance projection table.

    Resolves the table name from ``GOVERNANCE_PROJECTION_TABLE`` (fail-fast) and
    builds the resource via :func:`get_dynamodb_resource` (local endpoint only
    when set). This is the entry point the projection sync / read side should
    use.

    Args:
        region: Optional region override; otherwise ``AWS_REGION`` is required.

    Returns:
        A ``boto3`` DynamoDB Table resource bound to the projection table.

    Raises:
        DynamoDBConfigError: A required env var (table name or region) is
            missing/blank.
    """
    table_name = require_env(PROJECTION_TABLE_ENV_VAR)
    resource = get_dynamodb_resource(region=region)
    return resource.Table(table_name)
