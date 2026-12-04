"""
Multi-Tenant Context Management for myAdmin

This module provides tenant context extraction, validation, and filtering
for multi-tenant database operations.

Based on the architecture at .kiro/specs/Common/Multitennant/architecture.md
"""

import base64
import functools
import inspect
import json
import logging
from collections.abc import Callable
from typing import Any

# Module logger. Uses the stdlib ``logging`` only (no Flask coupling), so it is safe
# on the Flask-free SAM plane. Mirrors the pattern in ``auth.cognito_utils``.
logger = logging.getLogger(__name__)

# NOTE: Flask is intentionally NOT imported at module scope. This module is part of
# the `auth` package, which is re-exported by `auth/__init__.py` and vendored onto
# the Flask-free SAM/Lambda plane (via `sam/pretokengen/handler.py` importing
# `auth.cognito_utils`). A top-level `from flask import ...` here made the entire
# `auth` package un-importable without Flask, collapsing the SAM test suite
# (ModuleNotFoundError: No module named 'flask'). `jsonify`/`request` are only ever
# needed at request time inside the `tenant_required` decorator, so they are
# imported lazily there. See spec full-test-suite-fixes-2026-09-26 task C1.


def get_user_tenants(jwt_token: str) -> list[str]:
    """
    Extract custom:tenants from the JWT token — from the VERIFIED token.

    R2.3 (S2): the tenant authorization list is the set of tenants the *verified*
    token authorizes. This first attempts cryptographic verification via the shared
    JWTVerifier singleton (:func:`auth.cognito_utils.get_verified_tenants`) and reads
    ``custom:tenants`` only from the verified payload. The unverified base64 decode
    below is used ONLY when the verifier is not configured (local dev / tests without
    Cognito env vars), mirroring the auth fallback in ``cognito_utils`` — never as a
    source of truth in a verifying environment.

    A token that is present but fails verification yields an empty list (no access),
    never a trusted tenant list from an unverified decode.

    Args:
        jwt_token: JWT token string

    Returns:
        list: List of tenant names the verified token authorizes
    """
    # Preferred path: read tenants from the cryptographically verified token.
    try:
        from auth.cognito_utils import get_verified_tenants

        verified = get_verified_tenants(jwt_token)
        if verified is not None:
            # Verifier is configured and the token verified: this list is the
            # source of truth. (Empty list means the verified token has no tenants.)
            return verified
        # verified is None -> verifier not configured; fall through to base64
        # fallback for local dev / tests without Cognito env vars.
    except Exception as e:
        # Verifier is configured but the token failed verification (bad signature,
        # wrong issuer/audience, expired, malformed). An unverified token must NOT
        # yield a trusted tenant list, so deny by returning no tenants.
        print(
            f"[Backend] Token failed verification; no tenants granted: "
            f"{type(e).__name__}",
            flush=True,
        )
        return []

    # --- Fallback (verifier not configured): unverified base64 payload decode. ---
    try:
        # Split JWT token into parts
        parts = jwt_token.split(".")
        if len(parts) != 3:
            return []

        # Decode payload (second part of JWT)
        payload_encoded = parts[1]

        # Add padding if necessary
        padding = 4 - (len(payload_encoded) % 4)
        if padding != 4:
            payload_encoded += "=" * padding

        # Decode base64
        payload_decoded = base64.urlsafe_b64decode(payload_encoded)
        payload = json.loads(payload_decoded)

        # Extract custom:tenants attribute
        tenants = payload.get("custom:tenants", [])

        print(
            f"[Backend] Raw tenants from JWT: {tenants} (type: {type(tenants).__name__})",
            flush=True,
        )

        # Handle both string (JSON array) and list formats
        if isinstance(tenants, str):
            try:
                # Handle escaped quotes like [\"ExampleTenant\",\"MyTenant\"]
                if tenants.startswith("[") and "\\" in tenants:
                    print(
                        "[Backend] Detected escaped quotes, unescaping...", flush=True
                    )
                    # Replace escaped quotes with regular quotes
                    tenants = tenants.replace('\\"', '"').replace("\\'", "'")
                    print(f"[Backend] After unescaping: {tenants}", flush=True)

                # Try to parse as JSON
                tenants = json.loads(tenants)
                print(f"[Backend] Parsed tenants: {tenants}", flush=True)
            except json.JSONDecodeError as e:
                print(
                    f"[Backend] JSON parse failed: {e}, treating as single tenant",
                    flush=True,
                )
                tenants = [tenants] if tenants else []
        elif not isinstance(tenants, list):
            tenants = [tenants] if tenants else []

        print(f"[Backend] Final tenants list: {tenants}", flush=True)
        return tenants

    except Exception as e:
        print(f"Error extracting tenants from JWT: {e}", flush=True)
        import traceback

        traceback.print_exc()
        return []


def get_current_tenant(request_obj: Any) -> str | None:
    """
    Get tenant from request header or JWT token

    Priority:
    1. X-Tenant header (user selected)
    2. Only the user's single tenant from JWT custom:tenants (safe degenerate case)

    FAIL-LOUD (Deliverable #3 / design D3): a user whose verified token lists
    MULTIPLE tenants and who did not explicitly select one does NOT get an
    implicit "first tenant" default — this would be a MASKING fallback that
    could expose wrong-tenant data. Instead we return None, so the caller
    (via validate_tenant_access) produces an explicit "No tenant specified"
    error.

    Args:
        request_obj: Flask request object

    Returns:
        str: Tenant name, or None if no explicit selection and not a single-
        tenant user
    """
    # Option 1: From X-Tenant header (user selected)
    tenant = request_obj.headers.get("X-Tenant")

    if tenant:
        return tenant

    # Option 2: From JWT token - ONLY for single-tenant users (safe degenerate)
    auth_header = request_obj.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        jwt_token = auth_header.replace("Bearer ", "").strip()
        tenants = get_user_tenants(jwt_token)
        if len(tenants) == 1:
            # Single-tenant user: safe to auto-select their only tenant
            return tenants[0]
        # Multi-tenant user without explicit X-Tenant header: return None
        # so caller fails loud with explicit "No tenant specified" error
        # (deny-don't-default, s5f template)

    return None


def is_tenant_admin(
    user_roles: list[str], tenant: str, user_tenants: list[str]
) -> bool:
    """
    Check if user is admin for specific tenant

    Args:
        user_roles: List of user's Cognito groups
        tenant: Tenant name to check
        user_tenants: List of tenants user has access to

    Returns:
        bool: True if user is Tenant_Admin for this tenant
    """
    has_admin_role = "Tenant_Admin" in user_roles
    has_tenant_access = tenant in user_tenants
    return has_admin_role and has_tenant_access


def validate_tenant_access(
    user_tenants: list[str], requested_tenant: str
) -> tuple[bool, dict[str, Any] | None]:
    """
    Validate user has access to requested tenant

    Args:
        user_tenants: List of tenants user has access to
        requested_tenant: Tenant being requested

    Returns:
        tuple: (is_authorized, error_response)
    """
    if not requested_tenant:
        return False, {
            "error": "No tenant specified",
            "details": "X-Tenant header or JWT custom:tenants required",
        }

    if requested_tenant not in user_tenants:
        return False, {
            "error": "Access denied to tenant",
            "details": f"User does not have access to tenant: {requested_tenant}",
        }

    return True, None


def _log_sysadmin_bypass(
    user_email: str,
    user_roles: list[str],
    injected_tenant: str | None,
    route: str,
    request_obj=None,
) -> None:
    """Emit a structured audit-log entry when a SysAdmin uses the tenant bypass.

    F2 (security-assessment-2026-09-26 M1): ``tenant_required(allow_sysadmin=True)``
    injects the client-supplied ``X-Tenant`` header WITHOUT validating it against the
    caller's verified ``custom:tenants`` — a legitimate but real cross-tenant
    capability. This records *who* exercised it, *which* tenant they injected, and
    *on what route*, so the bypass is auditable rather than an untracked ``print``.

    Reuses the established audit pattern in
    :func:`auth.cognito_utils.log_successful_access` (structured JSON via
    ``ACCESS_LOG:``) rather than inventing a new logging scheme. ``cognito_utils`` is
    imported lazily to keep the ``auth`` package importable on the Flask-free SAM
    plane (see the module-level note).

    Args:
        user_email: Authenticated caller's email (injected by ``cognito_required``).
        user_roles: Caller's global roles.
        injected_tenant: The unvalidated tenant selected via the ``X-Tenant`` header.
        route: The handler function name being invoked.
        request_obj: Optional Flask request, used to record the HTTP method/path.
    """
    details: dict[str, Any] = {
        "injected_tenant": injected_tenant,
        "route": route,
        "bypass": "allow_sysadmin",
        "tenant_validated": False,
    }
    if request_obj is not None:
        try:
            details["method"] = request_obj.method
            details["path"] = request_obj.path
        except AttributeError:
            # Never let audit-log enrichment break the request path. A request-like
            # object missing ``method``/``path`` just yields a less-detailed audit
            # record; log at debug so the swallow is visible without adding noise.
            logger.debug(
                "sysadmin bypass audit: request enrichment skipped (missing method/path)",
                exc_info=True,
            )

    try:
        from auth.cognito_utils import log_successful_access

        log_successful_access(
            user_email=user_email,
            user_roles=user_roles,
            operation="sysadmin_tenant_bypass",
            details=details,
        )
    except Exception as e:
        # Auditing must never take down the route; fall back to a flushed print so
        # the bypass is still visible in logs even if the audit helper is unavailable.
        print(
            "SYSADMIN_BYPASS_AUDIT_FALLBACK: "
            + json.dumps({"user_email": user_email, **details})
            + f" (audit-helper error: {type(e).__name__})",
            flush=True,
        )


def tenant_required(allow_sysadmin: bool = False) -> Callable[..., Any]:
    """
    Decorator to enforce tenant context on routes

    This decorator:
    1. Extracts tenant from X-Tenant header or JWT
    2. Validates user has access to the tenant
    3. Injects tenant and user_tenants into route function

    Args:
        allow_sysadmin: If True, SysAdmin can bypass tenant validation (for system operations)

    Usage:
        @app.route('/api/invoices', methods=['GET'])
        @cognito_required(required_permissions=['invoices_read'])
        @tenant_required()
        def get_invoices(user_email, user_roles, tenant, user_tenants):
            # tenant is validated and injected
            query = "SELECT * FROM mutaties WHERE administration = %s"
            results = db.execute_query(query, [tenant])
            return jsonify(results)
    """

    def decorator(f: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(f)
        def decorated_function(*args: Any, **kwargs: Any) -> Any:
            # Flask is imported lazily (request-time only) so that importing this
            # module — and therefore the whole `auth` package — does not require
            # Flask on the SAM/Lambda plane. See the module-level note (task C1).
            from flask import jsonify, request

            # Get user_roles from kwargs (injected by cognito_required)
            user_roles = kwargs.get("user_roles", [])
            # user_email is injected by cognito_required alongside user_roles.
            user_email = kwargs.get("user_email", "unknown")

            # Extract tenant from request
            tenant = get_current_tenant(request)

            # Extract user tenants from JWT
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                jwt_token = auth_header.replace("Bearer ", "").strip()
                user_tenants = get_user_tenants(jwt_token)
            else:
                user_tenants = []

            # SysAdmin bypass (if allowed)
            if allow_sysadmin and "SysAdmin" in user_roles:
                # F2 (security-assessment-2026-09-26 M1): on an allow_sysadmin
                # route the client-supplied X-Tenant header is injected WITHOUT
                # membership validation — a real cross-tenant capability. Emit a
                # STRUCTURED audit trail (not a bare print) of who used the
                # bypass, which tenant they injected, and on what route, reusing
                # the established `log_successful_access` audit pattern.
                _log_sysadmin_bypass(
                    user_email=user_email,
                    user_roles=user_roles,
                    injected_tenant=tenant,
                    route=f.__name__,
                    request_obj=request,
                )
                kwargs["tenant"] = tenant
                kwargs["user_tenants"] = user_tenants
                return f(*args, **kwargs)

            # Validate tenant access
            is_authorized, error_response = validate_tenant_access(user_tenants, tenant)

            if not is_authorized:
                print(
                    f"❌ Tenant access denied for {f.__name__}: {error_response}",
                    flush=True,
                )
                return jsonify(error_response), 403

            print(f"✅ Tenant access granted for {f.__name__}: {tenant}", flush=True)

            # Inject tenant context into route function
            kwargs["tenant"] = tenant
            kwargs["user_tenants"] = user_tenants

            return f(*args, **kwargs)

        # Sentinel marker so route-coverage audits/tests (S2 T6, R1.1) can
        # detect tenant scoping by introspection. Set AFTER functools.wraps so
        # it reflects THIS layer rather than an inner wrapped function.
        decorated_function._tenant_required = True

        return decorated_function

    return decorator


def _extract_request_tenant_context(
    request_obj,
) -> tuple[str | None, list[str], dict[str, Any] | None]:
    """Extract the tenant + the caller's verified tenant list from a request.

    Single home for the legacy tenant-admin route guard's request handling
    (code-quality-fixes-2026-11-12 task 1). Returns
    ``(tenant, user_tenants, auth_error)``; ``auth_error`` is the legacy 401
    body when the request carries no ``Bearer`` token.
    """
    tenant = get_current_tenant(request_obj)

    auth_header = request_obj.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return tenant, [], {"error": "Invalid authorization"}

    jwt_token = auth_header.replace("Bearer ", "").strip()
    return tenant, get_user_tenants(jwt_token), None


def _legacy_tenant_guard(*, require_tenant_admin: bool) -> Callable[..., Any]:
    """Build the guard decorator shared by the tenant-admin route modules.

    The ONE implementation behind :func:`tenant_admin_required` and
    :func:`tenant_membership_required`; it replaces the per-handler guards that
    were copy-pasted across eight route modules
    (code-quality-fixes-2026-11-12 task 1).

    Response envelopes are byte-identical to the deleted inline guards:

    - missing/non-Bearer ``Authorization`` -> 401
      ``{"error": "Invalid authorization"}``
    - ``require_tenant_admin=True`` and the caller is not ``Tenant_Admin`` for
      the tenant -> 403 ``{"error": "Tenant admin access required"}``
    - ``require_tenant_admin=False`` and the caller cannot access the tenant ->
      403 ``{"error": "Access denied", "message": ...}``

    Args:
        require_tenant_admin: When True the guard additionally requires the
            ``Tenant_Admin`` role for the resolved tenant.
    """

    def decorator(f: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(f)
        def decorated_function(*args: Any, **kwargs: Any) -> Any:
            # Flask is imported lazily for the same Flask-free SAM-plane reason
            # documented on `tenant_required` above.
            from flask import jsonify, request

            tenant, user_tenants, auth_error = _extract_request_tenant_context(request)
            if auth_error is not None:
                return jsonify(auth_error), 401

            if require_tenant_admin:
                allowed = is_tenant_admin(
                    kwargs.get("user_roles", []), tenant, user_tenants
                )
            else:
                allowed = tenant in user_tenants

            if not allowed:
                if require_tenant_admin:
                    return jsonify({"error": "Tenant admin access required"}), 403
                return (
                    jsonify(
                        {
                            "error": "Access denied",
                            "message": f"You do not have access to tenant: {tenant}",
                        }
                    ),
                    403,
                )

            # Inject tenant context into the route function. ``user_tenants`` is
            # only passed when the handler asks for it, so the guard can also be
            # used by handlers that need no more than the resolved tenant.
            kwargs["tenant"] = tenant
            if "user_tenants" in inspect.signature(f).parameters:
                kwargs["user_tenants"] = user_tenants
            return f(*args, **kwargs)

        # Sentinel marker so route-coverage audits/tests can detect tenant
        # scoping by introspection (same convention as `tenant_required`).
        decorated_function._tenant_required = True

        return decorated_function

    return decorator


def tenant_admin_required() -> Callable[..., Any]:
    """Require ``Tenant_Admin`` for the request's verified tenant.

    Decorator counterpart of the legacy inline guard. Expects
    ``@cognito_required(...)`` to run first (it injects ``user_roles``) and
    injects ``tenant`` (plus ``user_tenants`` when the handler declares it).

    Usage:
        @app.route('/api/tenant-admin/example')
        @cognito_required(required_permissions=[])
        @tenant_admin_required()
        def example(user_email, user_roles, tenant):
            ...
    """
    return _legacy_tenant_guard(require_tenant_admin=True)


def tenant_membership_required() -> Callable[..., Any]:
    """Require the caller to have access to the request's verified tenant.

    Membership-only counterpart of the legacy inline guard, used where
    ``@cognito_required(required_roles=["Tenant_Admin"])`` already enforces the
    admin role. Injects ``tenant`` (plus ``user_tenants`` when declared).
    """
    return _legacy_tenant_guard(require_tenant_admin=False)


def add_tenant_filter(
    query: str, params: list[Any], tenant: str, table_alias: str | None = None
) -> tuple[str, list[Any]]:
    """
    Add tenant filter to SQL query

    Args:
        query: SQL query string
        params: Query parameters list
        tenant: Tenant name to filter by
        table_alias: Optional table alias (e.g., 'm' for 'mutaties m')

    Returns:
        tuple: (modified_query, modified_params)

    Example:
        query = "SELECT * FROM mutaties WHERE TransactionDate > %s"
        params = ['2024-01-01']
        query, params = add_tenant_filter(query, params, 'ExampleTenant')
        # Result: "SELECT * FROM mutaties WHERE TransactionDate > %s AND administration = %s"
        # params: ['2024-01-01', 'ExampleTenant']
    """
    # Determine the column reference
    column = f"{table_alias}.administration" if table_alias else "administration"

    # Check if query already has WHERE clause
    if "WHERE" in query.upper():
        # Add AND condition
        query = f"{query} AND {column} = %s"
    else:
        # Add WHERE clause
        query = f"{query} WHERE {column} = %s"

    # Add tenant to params
    params = list(params) + [tenant]

    return query, params


def _map_config_key_to_param(config_key: str) -> tuple[str, str]:
    """Map a tenant_config key to (namespace, key) in parameters table."""
    if config_key.startswith("google_drive_"):
        return ("storage", config_key)
    if config_key.startswith("storage_"):
        return ("storage", config_key[len("storage_") :])
    if config_key.startswith("company_") or config_key == "contact_email":
        return ("str_branding", config_key)
    return ("config", config_key)


def get_tenant_config(
    db: Any, tenant: str, config_key: str, is_secret: bool = False
) -> str | None:
    """
    Get tenant configuration value.

    Reads from parameters table via ParameterService (primary),
    falls back to tenant_config table (legacy) during migration.
    """
    try:
        from services.parameter_service import ParameterService

        ps = ParameterService(db)
        namespace, key = _map_config_key_to_param(config_key)
        value = ps.get_param(namespace, key, tenant=tenant)
        if value is not None:
            return str(value) if not isinstance(value, str) else value

        # Fallback: read from legacy tenant_config table
        query = """
            SELECT config_value, is_secret 
            FROM tenant_config 
            WHERE administration = %s AND config_key = %s
        """
        result = db.execute_query(query, [tenant, config_key], fetch=True)
        if result and len(result) > 0:
            return result[0].get("config_value")
        return None
    except Exception as e:
        print(f"Error getting tenant config: {e}", flush=True)
        return None


def set_tenant_config(
    db: Any,
    tenant: str,
    config_key: str,
    config_value: str,
    is_secret: bool = False,
    created_by: str | None = None,
) -> bool:
    """
    Set tenant configuration value.

    Writes to both parameters table (primary) and tenant_config (legacy)
    for backward compatibility during migration.
    """
    try:
        from services.parameter_service import ParameterService

        ps = ParameterService(db)
        namespace, key = _map_config_key_to_param(config_key)
        ps.set_param(
            scope="tenant",
            scope_id=tenant,
            namespace=namespace,
            key=key,
            value=config_value,
            value_type="string",
            is_secret=is_secret,
            created_by=created_by,
        )

        # Also write to legacy table for backward compat
        query = """
            INSERT INTO tenant_config (administration, config_key, config_value, is_secret, created_by)
            VALUES (%s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE 
                config_value = VALUES(config_value),
                updated_at = CURRENT_TIMESTAMP
        """
        db.execute_query(
            query,
            [tenant, config_key, config_value, is_secret, created_by],
            fetch=False,
            commit=True,
        )
        return True
    except Exception as e:
        print(f"Error setting tenant config: {e}", flush=True)
        return False
