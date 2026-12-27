"""
AWS Cognito Authentication Utilities for myAdmin

This module provides JWT token validation, role extraction, and permission checking
for AWS Cognito-based authentication in Flask applications.

Uses cryptographic JWT verification via JWTVerifier when Cognito environment variables
are configured. It prefers the multi-pool issuer->pool registry (COGNITO_POOL_KEYS,
S2 T3/T13a) so production Pool A and the standing test pool are both verified on the
live auth path; it falls back to the legacy single-pool env vars when the registry is
not declared. Falls back to base64 payload decoding only when no verifier can be
configured (e.g., local development without Cognito access).

Based on the implementation guide at .kiro/specs/Common/Cognito/_archive/implementation-guide.md
"""

import functools
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ── Extracted collaborators (code-quality-fixes-2026-12-01 task 11) ──────────────────
# The response builders, the role/permission table and the unverified base64 fallback now
# live in their own modules and are re-exported here, so every existing import of
# `auth.cognito_utils` keeps resolving unchanged (routes, `auth/__init__`, the SAM-plane
# readers and the tests all import this module's surface).
from auth.cognito_base64 import (
    _extract_with_base64,
    _normalize_tenants_claim,
)
from auth.cognito_responses import (
    cors_headers,  # noqa: F401 (surface compat)
    create_error_response,
    create_success_response,  # noqa: F401 (surface compat)
    handle_options_request,  # noqa: F401 (surface compat)
)
from auth.cognito_roles import (
    ROLE_PERMISSIONS,  # noqa: F401 (surface compat)
    get_permissions_for_roles,  # noqa: F401 (surface compat)
    validate_permissions,
)

# --- JWT Verifier Singleton ---

_jwt_verifier_instance = None
_jwt_verifier_init_attempted = False


def _get_jwt_verifier():
    """
    Get or create the singleton JWTVerifier instance.

    Lazily initializes the verifier on first use. Selection order (S2 T13b, R3.2 —
    pools are configuration, not code; R1.2/R1.3/R6.1):

    1. **Multi-pool registry** — if ``COGNITO_POOL_KEYS`` is set and non-blank, build
       a verifier over the full issuer->pool registry (:func:`load_pool_registry`).
       This activates every registered pool, including the test pool and the T13a
       production **Pool A** entry, on the live auth path. If the registry is
       misconfigured (:class:`PoolRegistryError`), log the error and return ``None``
       — verification is unavailable, never a token-accepting fallback.
    2. **Legacy single pool** — else, if all of ``COGNITO_USER_POOL_ID`` /
       ``COGNITO_REGION`` / ``COGNITO_APP_CLIENT_ID`` are set, build a
       backward-compatible single-pool verifier (:meth:`JWTVerifier.from_single_pool`).
    3. **Neither** — return ``None``; the base64 fallback applies (local dev / tests
       without any Cognito config).

    No dangerous fallback: a misconfigured registry returns ``None`` (verification
    unavailable), it never returns a verifier that would accept unverified tokens.

    Returns:
        JWTVerifier instance, or None if no verifier could be configured.
    """
    global _jwt_verifier_instance, _jwt_verifier_init_attempted

    if _jwt_verifier_instance is not None:
        return _jwt_verifier_instance

    if _jwt_verifier_init_attempted:
        # Already tried and failed — don't retry every request
        return None

    _jwt_verifier_init_attempted = True

    from auth.jwt_verifier import JWTVerifier

    # (1) Multi-pool registry path — pools are configuration (R3.2). When
    # COGNITO_POOL_KEYS is declared, the registry is the source of truth; it
    # includes the test pool and the T13a production Pool A entry.
    pool_keys = os.environ.get("COGNITO_POOL_KEYS")
    if pool_keys is not None and pool_keys.strip() != "":
        from auth.pool_registry import PoolRegistryError, load_pool_registry

        try:
            registry = load_pool_registry()
        except PoolRegistryError as e:
            # Misconfigured registry: verification is UNAVAILABLE. Return None (no
            # verifier) rather than any token-accepting path (no-dangerous-fallbacks,
            # R1.3). This surfaces as the dev base64 fallback where no verifier was
            # ever configured; it never weakens verification where one was expected.
            logger.error(
                "JWT cryptographic verification unavailable: issuer->pool registry "
                "is misconfigured (%s). No verifier will be used.",
                str(e),
            )
            return None

        _jwt_verifier_instance = JWTVerifier(registry=registry)
        logger.info(
            "JWT verification enabled (registry: %s)",
            ", ".join(registry.issuers()),
        )
        return _jwt_verifier_instance

    # (2) Legacy single-pool path (backward compatible).
    user_pool_id = os.environ.get("COGNITO_USER_POOL_ID")
    region = os.environ.get("COGNITO_REGION")
    app_client_id = os.environ.get("COGNITO_APP_CLIENT_ID")

    if all([user_pool_id, region, app_client_id]):
        _jwt_verifier_instance = JWTVerifier.from_single_pool(
            user_pool_id=user_pool_id,
            region=region,
            app_client_id=app_client_id,
        )
        logger.info("JWT cryptographic verification enabled (single-pool).")
        return _jwt_verifier_instance

    # (3) Neither configured — base64 fallback for local dev / tests.
    #
    # H1 (risk F1): the base64 fallback trusts an UNSIGNED token payload, so an
    # attacker could forge cognito:groups. It is only ever acceptable off-production
    # (local dev / tests). In production — or wherever the operator has explicitly
    # opted in via REQUIRE_JWT_VERIFICATION=true — a missing verifier is a hard
    # misconfiguration, not a licence to downgrade auth. We log LOUDLY here; the
    # actual fail-closed rejection happens in extract_user_credentials (which turns
    # a None verifier into 503 rather than falling through to _extract_with_base64).
    if _jwt_verification_required():
        logger.error(
            "JWT cryptographic verification is REQUIRED (RAILWAY_ENVIRONMENT=production "
            "or REQUIRE_JWT_VERIFICATION=true) but NO verifier could be configured: "
            "neither COGNITO_POOL_KEYS nor the legacy single-pool env vars "
            "(COGNITO_USER_POOL_ID, COGNITO_REGION, COGNITO_APP_CLIENT_ID) are set. "
            "Authentication will FAIL CLOSED (503) — the unsigned base64 fallback is "
            "disabled in this environment. Configure a Cognito verifier."
        )
    else:
        logger.warning(
            "JWT cryptographic verification disabled: neither COGNITO_POOL_KEYS nor the "
            "legacy single-pool env vars (COGNITO_USER_POOL_ID, COGNITO_REGION, "
            "COGNITO_APP_CLIENT_ID) are configured. Falling back to base64 payload "
            "decoding (safe for local dev / tests only, NOT production)."
        )
    return None


def _jwt_verification_required() -> bool:
    """Whether a cryptographic JWT verifier is MANDATORY in this environment (H1, F1).

    The unsigned base64 fallback (:func:`_extract_with_base64`) is only acceptable
    off-production. This returns ``True`` — meaning "no verifier => fail closed, never
    fall through to base64" — when either:

    * ``RAILWAY_ENVIRONMENT`` is ``"production"`` (case-insensitive), or
    * the operator has explicitly opted in with ``REQUIRE_JWT_VERIFICATION=true``.

    Kept as a tiny, independently testable predicate so the fail-closed decision has a
    single source of truth (mirrors the ``RAILWAY_ENVIRONMENT != "production"`` gate
    used elsewhere, e.g. app.py CORS origins).
    """
    if os.environ.get("RAILWAY_ENVIRONMENT", "").lower() == "production":
        return True
    return os.environ.get("REQUIRE_JWT_VERIFICATION", "false").lower() == "true"


def extract_user_credentials(
    event: dict[str, Any],
) -> tuple[str | None, list[str] | None, dict[str, Any] | None]:
    """
    Extract user credentials from Lambda event or Flask request

    This function handles both AWS Lambda events and Flask requests.
    It extracts the JWT token from the Authorization header and either:
    - Verifies it cryptographically via JWTVerifier (when Cognito env vars are configured)
    - Falls back to base64 payload decoding (when env vars are missing)

    Args:
        event: Lambda event dict or Flask request object

    Returns:
        tuple: (user_email, user_roles, error_response)
            - user_email: User's email address
            - user_roles: List of Cognito groups (roles)
            - error_response: Error response dict if authentication fails, None otherwise
    """
    try:
        # Handle Flask request object
        if hasattr(event, "headers"):
            headers = dict(event.headers)
        # Handle Lambda event dict
        elif isinstance(event, dict):
            headers = event.get("headers", {})
        else:
            return None, None, create_error_response(400, "Invalid request format")

        # Normalize header keys to lowercase for case-insensitive lookup
        headers_lower = {k.lower(): v for k, v in headers.items()}

        # Extract Authorization header
        auth_header = headers_lower.get("authorization")

        if not auth_header:
            return (
                None,
                None,
                create_error_response(401, "Missing or invalid Authorization header"),
            )

        # Validate Bearer token format
        if not auth_header.startswith("Bearer "):
            return (
                None,
                None,
                create_error_response(401, "Missing or invalid Authorization header"),
            )

        # Extract JWT token
        jwt_token = auth_header.replace("Bearer ", "").strip()

        if not jwt_token:
            return (
                None,
                None,
                create_error_response(401, "Missing or invalid Authorization header"),
            )

        # Try cryptographic verification first
        verifier = _get_jwt_verifier()
        if verifier is not None:
            return _extract_with_verifier(verifier, jwt_token)

        # H1 (risk F1): FAIL CLOSED when a verifier is required but unconfigured.
        # In production (RAILWAY_ENVIRONMENT=production) or when REQUIRE_JWT_VERIFICATION
        # is explicitly true, we MUST NOT fall through to the unsigned base64 path —
        # doing so would trust an attacker-forgeable cognito:groups claim. Reject every
        # request with 503 instead. The base64 fallback survives ONLY for local dev /
        # tests (verifier genuinely unconfigured AND not a verification-required env).
        if _jwt_verification_required():
            return (
                None,
                None,
                create_error_response(
                    503,
                    "Authentication service unavailable",
                    "JWT verification is required in this environment but is not "
                    "configured.",
                ),
            )

        # Fallback: base64 payload decoding (no cryptographic verification) —
        # local dev / tests only.
        return _extract_with_base64(jwt_token)

    except Exception as e:
        logger.error(
            f"Error extracting user credentials: {type(e).__name__}", exc_info=False
        )
        return (
            None,
            None,
            create_error_response(500, "Internal server error during authentication"),
        )


def _extract_with_verifier(
    verifier, jwt_token: str
) -> tuple[str | None, list[str] | None, dict[str, Any] | None]:
    """
    Extract credentials using cryptographic JWT verification.

    Maps JWTVerifier exceptions to proper HTTP error responses.

    Args:
        verifier: JWTVerifier instance
        jwt_token: Raw JWT token string (without 'Bearer ' prefix)

    Returns:
        tuple: (user_email, user_roles, error_response)
    """
    from auth.jwt_verifier import (
        InvalidTokenError,
        ServiceUnavailableError,
        TokenExpiredError,
    )

    try:
        payload = verifier.verify_token(jwt_token)
    except TokenExpiredError:
        return None, None, create_error_response(401, "Token has expired")
    except InvalidTokenError as e:
        return None, None, create_error_response(401, e.message)
    except ServiceUnavailableError as e:
        return None, None, create_error_response(503, e.message)

    # Extract user email (try multiple fields for compatibility)
    user_email = payload.get("email") or payload.get("username") or payload.get("sub")

    if not user_email:
        return (
            None,
            None,
            create_error_response(401, "No user identifier found in JWT token"),
        )

    # Extract user roles from cognito:groups claim
    user_roles = payload.get("cognito:groups", [])

    # Ensure user_roles is a list
    if not isinstance(user_roles, list):
        user_roles = [user_roles] if user_roles else []

    return user_email, user_roles, None


def get_verified_tenants(jwt_token: str) -> list[str] | None:
    """Return the ``custom:tenants`` list from a **cryptographically verified** token.

    This is the R2.3 source of truth for tenant authorization on the Flask plane:
    the tenant list is read only after the token's signature, issuer, audience, and
    expiry are verified by :class:`JWTVerifier`. A client-supplied header is never a
    source for this list.

    Returns:
        - A list of tenant names when the verifier is configured and the token
          verifies (an empty list if the verified token carries no tenants).
        - ``None`` when the verifier is not configured (missing Cognito env vars),
          signalling the caller to use the base64 fallback used in local dev/tests.

    Raises:
        The underlying JWTVerifier exceptions (InvalidTokenError, TokenExpiredError,
        ServiceUnavailableError) when a token is present but fails verification — an
        unverified token must never yield a trusted tenant list.
    """
    verifier = _get_jwt_verifier()
    if verifier is None:
        # No cryptographic verification available (local dev / tests without
        # Cognito env vars). Signal the caller to use the base64 fallback.
        return None

    payload = verifier.verify_token(jwt_token)
    return _normalize_tenants_claim(payload.get("custom:tenants", []))


def log_successful_access(
    user_email: str,
    user_roles: list[str],
    operation: str,
    details: dict[str, Any] | None = None,
):
    """
    Log successful access for audit trail

    Args:
        user_email: User's email
        user_roles: User's roles
        operation: Operation being performed
        details: Optional additional details
    """
    log_entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "user_email": user_email,
        "user_roles": user_roles,
        "operation": operation,
        "status": "success",
    }

    if details:
        log_entry["details"] = details

    # Print to CloudWatch Logs (or your logging system)
    print(f"ACCESS_LOG: {json.dumps(log_entry)}")


def cognito_required(
    required_roles: list[str] | None = None,
    required_permissions: list[str] | None = None,
):
    """
    Decorator to protect Flask routes with Cognito authentication

    This decorator:
    1. Extracts JWT token from Authorization header
    2. Validates the token and extracts user credentials
    3. Checks if user has required roles (if specified)
    4. Checks if user has required permissions (if specified)
    5. Injects user_email and user_roles into the route function

    Args:
        required_roles: List of required Cognito groups (roles). User must have at least one.
        required_permissions: List of required permissions. User must have all.

    Usage:
        @app.route('/api/invoices', methods=['GET'])
        @cognito_required(required_roles=['Administrators', 'Accountants'])
        def get_invoices(user_email, user_roles):
            # Only admins and accountants can access
            pass

        @app.route('/api/reports', methods=['GET'])
        @cognito_required(required_permissions=['reports_read'])
        def get_reports(user_email, user_roles):
            # Anyone with reports_read permission can access
            pass
    """

    def decorator(f):
        @functools.wraps(f)
        def decorated_function(*args, **kwargs):
            from flask import jsonify, request

            # Debug: Log request info
            logger.debug(f"Request to {f.__name__}: {request.method} {request.path}")

            # Extract user credentials from request
            user_email, user_roles, auth_error = extract_user_credentials(request)

            if auth_error:
                # Return Flask JSON response
                logger.debug(
                    f"Auth error for {f.__name__}: {auth_error.get('statusCode')}"
                )
                return jsonify(json.loads(auth_error["body"])), auth_error["statusCode"]

            # Split: global roles from JWT, per-tenant roles from DB.
            # MySQL-merged roles are authoritative (Single source of truth
            # for roles - deliverable 4). On DB failure we fail loud via
            # RoleDivergenceError instead of silently degrading to JWT-only
            # (which would mask missing tenant entitlements).
            from auth.role_cache import RoleDivergenceError, get_tenant_roles
            from auth.tenant_context import get_current_tenant
            from database import DatabaseManager

            global_roles = [
                r
                for r in user_roles
                if r in ("SysAdmin", "Administrators", "System_CRUD")
            ]
            tenant = get_current_tenant(request)
            if tenant:
                db = DatabaseManager()
                try:
                    tenant_roles = get_tenant_roles(user_email, tenant, db)
                except Exception as db_error:
                    logger.error(
                        f"Database error resolving roles for user {user_email} "
                        f"in tenant {tenant}: {db_error}"
                    )
                    raise RoleDivergenceError(
                        f"Role divergence: unable to resolve roles for "
                        f"user {user_email} in tenant {tenant}: {db_error}"
                    ) from db_error
            else:
                tenant_roles = []
            user_roles = list(set(global_roles + tenant_roles))

            logger.debug(
                f"Auth success for {f.__name__}: {user_email} with roles {user_roles}"
            )

            # Check required roles (if specified)
            if required_roles and not any(
                role in user_roles for role in required_roles
            ):
                logger.debug(
                    f"Role check failed for {f.__name__}. Required: {required_roles}, User has: {user_roles}"
                )
                return jsonify(
                    {
                        "error": "Insufficient permissions",
                        "details": f"Required roles: {', '.join(required_roles)}",
                    }
                ), 403

            # Check required permissions (if specified)
            if required_permissions:
                is_authorized, error_response = validate_permissions(
                    user_roles, required_permissions
                )
                if not is_authorized:
                    return jsonify(json.loads(error_response["body"])), error_response[
                        "statusCode"
                    ]

            # Log successful access
            log_successful_access(user_email, user_roles, f.__name__)

            # Inject user credentials into route function
            kwargs["user_email"] = user_email
            kwargs["user_roles"] = user_roles

            return f(*args, **kwargs)

        # Sentinel marker so route-coverage audits/tests (S2 T6, R1.1) can
        # detect verified-JWT protection by introspection. functools.wraps
        # above copied f's attributes onto the wrapper (including any inner
        # marker); we set this AFTER wraps so it always reflects THIS layer.
        decorated_function._cognito_required = True

        return decorated_function

    return decorator
