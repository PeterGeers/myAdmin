"""
Tenant Admin Member-Scope Authoring Routes (s5d task 5.2)

Tenant_Admin endpoints to author a member-user's SCOPE grant (which members a
user may see), per the current verified tenant + module. These routes are a THIN
wrapper over :class:`services.user_tenant_scope_service.UserTenantScopeService`
(task 5.1) — the service owns validation, canonicalization, atomic overwrite,
clear-to-delete, and the ``enqueue_sync`` projection trigger. The route does the
Tenant_Admin auth + tenant/user resolution (mirroring ``tenant_admin_roles.py``)
and maps ``ScopeValidationError`` to a 400.

Endpoints (all ``@cognito_required(required_roles=["Tenant_Admin"])``, tenant from
the verified context — NEVER a body value; Property 1):
- ``GET  /api/tenant-admin/users/<username>/scope/<module>``   — current grant
  (``{ "scopes": {...} }``; empty object when none).
- ``PUT  /api/tenant-admin/users/<username>/scope/<module>``   — atomic overwrite
  of the ``(email, administration, module)`` row; body
  ``{ "scopes": { "<dimension>": ["<value>", ...] | ["*"] } }``; unknown
  dimension/value → 400; clearing all → row deleted (deny); fires
  ``enqueue_sync(tenant)`` (done inside the service).
- ``GET  /api/tenant-admin/scope-dimensions/<module>``         — the enabled scope
  dimensions + canonical values for the current tenant + module, read from the
  projected ``config#scope`` vocabulary (Option B; D4/R5.1), for the picker.
- ``GET  /api/tenant-admin/projection/status``                 — READ-ONLY delivered-vs-expected
  status of the tenant's projected record classes (``role#…`` role grants + ``scopegrant#…`` scope
  grants; Members/05). The sibling of ``POST /projection/resync`` below.

**Module token (path vs stored).** The API path segment is lower-case (s5d serves
``members``). The projection builder filters on ``_SCOPEGRANT_MODULE = "MEMBERS"``
(``projection_sync.py``) and the service's ``_load_dimension_meta`` reads the param
namespace as ``module.lower()``. So this route normalizes the path token to the
CANONICAL stored token via :func:`_canonical_module` (``members`` -> ``MEMBERS``)
and passes that stored token to the service — keeping authoring, storage, and the
projection filter byte-for-byte consistent (a PUT via this route actually projects).
"""

from botocore.exceptions import ClientError
from flask import Blueprint, jsonify, request
from flask.typing import ResponseReturnValue

from auth.admin_pool_resolver import PoolResolutionError
from auth.cognito_utils import cognito_required
from auth.tenant_context import tenant_membership_required
from database import DatabaseManager
from routes.error_responses import error_payload, error_response
from routes.sysadmin_helpers import _resolve_pool_id
from routes.tenant_admin_users import (
    cognito_client,
    get_user_attribute,
)
from services._projection_source import DatabaseSourceProvider
from services.projection_status_service import get_projection_status
from services.projection_sync_trigger import get_default_trigger
from services.scope_vocabulary import load_scope_dimensions
from services.user_tenant_scope_service import (
    ScopeValidationError,
    UserTenantScopeService,
)

# Create blueprint (same url_prefix + registration pattern as tenant_admin_roles).
tenant_admin_scope_bp = Blueprint(
    "tenant_admin_scope", __name__, url_prefix="/api/tenant-admin"
)

# The scope vocabulary is read from the projected ``config#scope`` row through the
# shared ``services.scope_vocabulary`` resolver (Option B) — the SAME seam the grant
# validators and the ``scopegrant#`` builder read, so the picker can never disagree
# with what a grant is then validated against (design D4/R5.1).

# Canonical stored/projected module tokens, keyed by their lower-cased path form.
# The projection builder filters on "MEMBERS" (projection_sync._SCOPEGRANT_MODULE);
# s5d serves only the MEMBERS slice. A future module adds its own entry here.
_CANONICAL_MODULES = {
    "members": "MEMBERS",
}


def _canonical_module(module: str) -> str | None:
    """Map a path ``<module>`` token to the CANONICAL stored/projected token.

    The API path is lower-case (``members``); the row + projection filter use the
    upper-case canonical token (``MEMBERS``). Returns ``None`` for an unknown
    module so the route can 404 rather than store an un-projectable token.
    """
    if not module:
        return None
    return _CANONICAL_MODULES.get(module.lower())


# ============================================================================
# Pool resolution (cognito-admin-pool-resolution)
# ============================================================================
#
# The target-user lookup below (admin_get_user) previously targeted the legacy
# single-pool COGNITO_USER_POOL_ID var (PROD in every environment) via a
# module-level USER_POOL_ID. It now resolves its target pool through the shared
# registry-backed resolver in token mode, keyed to the caller token's verified
# iss. Every route here is gated by @cognito_required(required_roles=
# ["Tenant_Admin"]) so the caller token is reliably present on the Flask request.
# Only the value passed as UserPoolId=... changes; every request/response
# contract is preserved. A PoolResolutionError (genuine misconfig) maps to a 500
# preserving the existing error tuple shape.
#
# ``_caller_token`` / ``_resolve_pool_id`` are the canonical copies imported from
# ``routes.sysadmin_helpers`` (task H2). They are re-exported into this module's
# namespace so handlers call them as module globals and existing patch points
# (``routes.tenant_admin_scope._resolve_pool_id``) keep working unchanged.


def _build_scope_service() -> UserTenantScopeService:
    """Construct the scope service with a ``DatabaseManager``.

    Mirrors how peer routes build ``DatabaseManager()``. The scope vocabulary is no
    longer injected as a ``ParameterService``: the service reads it from the
    projected ``config#scope`` row through the shared ``services.scope_vocabulary``
    resolver (Option B), so there is no MySQL mirror left to wire.
    """
    return UserTenantScopeService(DatabaseManager())


def _resolve_tenant_and_target(username: str, tenant: str):
    """Resolve the target user's email for the already-verified tenant.

    The caller's tenant comes from :func:`tenant_membership_required` (verified
    context, NEVER a body value), which also enforces that the caller can access
    it. Returns ``(target_email, None)`` on success, or ``(None,
    (json_response, status))`` when the target user cannot be resolved or does
    not belong to the tenant (404/403 respectively).
    """
    # Resolve the target Cognito pool from the caller token (token mode).
    try:
        user_pool_id = _resolve_pool_id()
    except PoolResolutionError as e:
        return None, error_response(
            e,
            "Failed to resolve admin pool",
            status=500,
            include_success=False,
            log_context="scope _resolve_pool_id",
        )

    # Resolve the target user and verify they belong to this tenant.
    try:
        user_response = cognito_client.admin_get_user(
            UserPoolId=user_pool_id, Username=username
        )
        target_user_tenants = get_user_attribute(
            user_response.get("UserAttributes", []), "custom:tenants"
        )
    except ClientError:
        return None, (jsonify({"error": f"User not found: {username}"}), 404)

    if not target_user_tenants or tenant not in target_user_tenants:
        return None, (
            jsonify(
                {
                    "error": "User not in this tenant",
                    "message": f"User {username} does not have access to tenant {tenant}",
                }
            ),
            403,
        )

    target_email = (
        get_user_attribute(user_response.get("UserAttributes", []), "email") or username
    )
    return target_email, None


# Scope Authoring Endpoints
# ============================================================================


@tenant_admin_scope_bp.route("/users/<username>/scope/<module>", methods=["GET"])
@cognito_required(required_roles=["Tenant_Admin"])
@tenant_membership_required()
def get_user_scope(
    username, module, user_email, user_roles, tenant
) -> ResponseReturnValue:
    """Return the user's current scope grant for the current tenant + module.

    ``{ "scopes": {...} }`` — an empty object when no grant exists (R1.1).
    """
    canonical_module = _canonical_module(module)
    if canonical_module is None:
        return jsonify({"error": f"Unknown module: {module}"}), 404

    target_email, err = _resolve_tenant_and_target(username, tenant)
    if err is not None:
        return err

    service = _build_scope_service()
    scopes = service.get_scope(target_email, tenant, canonical_module)
    return jsonify(
        {
            "success": True,
            "tenant": tenant,
            "module": canonical_module,
            "username": username,
            "scopes": scopes,
        }
    )


@tenant_admin_scope_bp.route("/users/<username>/scope/<module>", methods=["PUT"])
@cognito_required(required_roles=["Tenant_Admin"])
@tenant_membership_required()
def set_user_scope(
    username, module, user_email, user_roles, tenant
) -> ResponseReturnValue:
    """Atomically overwrite the user's scope grant for the current tenant + module.

    Body ``{ "scopes": { "<dimension>": ["<value>", ...] | ["*"] } }``. The service
    validates + canonicalizes each dimension/value (unknown → ``ScopeValidationError``
    → 400 here), overwrites the row (or DELETES it when the grant clears to empty —
    deny), and fires ``enqueue_sync(tenant)``. Returns the normalized scopes (R4.5).
    """
    canonical_module = _canonical_module(module)
    if canonical_module is None:
        return jsonify({"error": f"Unknown module: {module}"}), 404

    target_email, err = _resolve_tenant_and_target(username, tenant)
    if err is not None:
        return err

    data = request.get_json(silent=True) or {}
    scopes = data.get("scopes")
    if scopes is None:
        return jsonify({"success": False, "error": "scopes is required"}), 400

    service = _build_scope_service()
    try:
        normalized = service.set_scope(
            target_email,
            tenant,
            canonical_module,
            scopes,
            created_by=user_email,
        )
    except ScopeValidationError as e:
        # Deliberate validation error — return a generic caller-safe
        # message (not str(e), which CodeQL flags as stack-trace exposure).
        # Full exception logged server-side under error_id.
        return error_response(e, "Invalid scope configuration", status=400)

    print(
        f"AUDIT: Scope for {module} set on {username} by {user_email} "
        f"in tenant {tenant}: {normalized}",
        flush=True,
    )

    return jsonify(
        {
            "success": True,
            "tenant": tenant,
            "module": canonical_module,
            "username": username,
            "scopes": normalized,
        }
    )


@tenant_admin_scope_bp.route("/scope-dimensions/<module>", methods=["GET"])
@cognito_required(required_roles=["Tenant_Admin"])
@tenant_membership_required()
def get_scope_dimensions(module, user_email, user_roles, tenant) -> ResponseReturnValue:
    """Return the enabled scope dimensions + canonical values for the picker.

    Read from the projected ``config#scope`` vocabulary (Option B) — the
    module-plane-owned row whose authoritative author is the SAM write path
    (``PUT /members/config/scope``). The vocabulary itself is authored as a ``scope``
    attribute on each ``members.field_overlay`` field; the projection is the one
    place both planes read it, and this is the SAME resolver the grant validators
    and the ``scopegrant#`` builder use — so the picker can never offer a value that
    a grant would then be rejected for. Each returned dimension carries ``key``,
    ``label``, ``values`` (canonical), and ``field`` when present.

    Empty-is-valid: a tenant with no ``config#scope`` row (or no dimensions) gets an
    empty list, not an error. A projection read FAILURE surfaces as a 5xx rather than
    being masked as "no dimensions".
    """
    canonical_module = _canonical_module(module)
    if canonical_module is None:
        return jsonify({"error": f"Unknown module: {module}"}), 404

    raw_dimensions = load_scope_dimensions(tenant)

    dimensions = []
    for entry in raw_dimensions:
        if not entry.get("enabled", True):
            continue
        key = entry["key"]
        values = [v for v in (entry.get("values") or []) if isinstance(v, str)]
        dimension = {
            "key": key,
            "label": entry.get("label", key),
            "values": values,
        }
        if entry.get("field"):
            dimension["field"] = entry["field"]
        dimensions.append(dimension)

    return jsonify(
        {
            "success": True,
            "tenant": tenant,
            "module": canonical_module,
            "dimensions": dimensions,
            "count": len(dimensions),
        }
    )


# ============================================================================
# Manual "Re-sync now" (s5d task 5.3)
# ============================================================================


@tenant_admin_scope_bp.route("/projection/resync", methods=["POST"])
@cognito_required(required_roles=["Tenant_Admin"])
@tenant_membership_required()
def resync_projection(user_email, user_roles, tenant) -> ResponseReturnValue:
    """Force a full re-projection of the CURRENT tenant (convenience + recovery).

    A manual "Re-sync now" action (design → "Projection invocation + freshness"):
    it runs the trigger's forced/synchronous re-projection path — a GUARANTEED
    diff-and-replace (ODx4b) via ``ProjectionSync.sync_administration`` — for the
    current verified tenant ONLY (Property 1), and returns a small summary of the
    ``SyncResult`` (``written`` / ``removed`` counts).

    This is NOT the primary trigger: auto-on-write ``enqueue_sync`` remains the
    default so the projection is never silently stale. This surface is a recovery/
    convenience path (post-bulk-edit, or retry after a failed background sync).

    Unlike the best-effort auto-trigger (which swallows failures so a governance
    write is never broken), this is an EXPLICIT user action — a sync failure is
    surfaced as a 500 so the operator sees it.

    Tenant comes from the verified context (X-Tenant / JWT), NEVER a body value;
    the caller must have access to it (403 otherwise).
    """
    # Resolve the production-configured ProjectionSync the same way the on-change
    # trigger does (lazily-built DatabaseSourceProvider + ProjectionSync, steering
    # 31 fail-fast env), then run the FORCED full re-projection for this tenant
    # only — a guaranteed diff-and-replace that returns real written/removed counts
    # (NOT the debounced/best-effort enqueue).
    try:
        sync = get_default_trigger()._resolve_sync()
        result = sync.sync_administration(tenant)
    except Exception as e:
        payload = error_payload(
            e,
            "Projection resync failed",
            log_context=f"Projection resync FAILED for tenant {tenant} by {user_email}",
        )
        payload["tenant"] = tenant
        return jsonify(payload), 500

    written = getattr(result, "written", 0)
    removed = getattr(result, "deleted", 0)

    print(
        f"AUDIT: Projection resync for tenant {tenant} by {user_email}: "
        f"written={written} removed={removed}",
        flush=True,
    )

    return jsonify(
        {
            "success": True,
            "tenant": tenant,
            "written": written,
            "removed": removed,
        }
    )


# ============================================================================
# Projection delivered-vs-expected status (Members/05)
# ============================================================================


@tenant_admin_scope_bp.route("/projection/status", methods=["GET"])
@cognito_required(required_roles=["Tenant_Admin"])
@tenant_membership_required()
def projection_status(user_email, user_roles, tenant) -> ResponseReturnValue:
    """Report the CURRENT tenant's projected-vs-expected record classes (READ-ONLY).

    The sibling of ``POST /projection/resync``: it answers *is the module in sync with the MySQL
    system of record?* for the two record classes that are actually projected from the Flask plane
    — per-user role grants (``role#…``) and scope grants (``scopegrant#…``). The SAM-authored
    ``config#*`` rows are deliberately absent (they are written and read by the same plane, so a
    "projection" status for them is vacuous — Members/05).

    Read-only by construction: the service issues no MySQL write, no DynamoDB write, and never
    triggers a sync. The remedy for reported drift stays ``POST /projection/resync``. Tenant comes
    from the verified context (X-Tenant / JWT), NEVER a body value; a caller without access to it
    is rejected by the decorator.

    A failure resolving the status is surfaced as a 503 rather than a fabricated 0/0 — the SPA must
    be able to tell "status unavailable" from "not yet delivered" (Members/05 design §8).
    """
    try:
        status = get_projection_status(
            tenant, source_provider=DatabaseSourceProvider(DatabaseManager())
        )
    except Exception as e:
        return error_response(
            e,
            "Projection status unavailable",
            status=503,
            log_context=f"Projection status FAILED for tenant {tenant} by {user_email}",
        )

    return jsonify({"success": True, "tenant": tenant, **status})
