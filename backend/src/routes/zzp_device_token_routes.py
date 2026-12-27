"""ZZP device-token routes (B2 — device pairing).

Three authenticated endpoints; there is deliberately **no public route** in B2:

- ``POST   /api/zzp/device-tokens``       mint a device credential for a vehicle
- ``GET    /api/zzp/device-tokens``       list this tenant's devices
- ``DELETE /api/zzp/device-tokens/<id>``  revoke a device (idempotent)

Gates match every other ZZP route: ``@cognito_required(["zzp_crud"])`` +
``@tenant_required()`` + ``@module_required("ZZP")``. The mint is rate-limited per user;
the plaintext token is returned once and never logged.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-intake/design.md §3
"""

import logging

from flask import Blueprint, jsonify, request
from flask.typing import ResponseReturnValue

from auth.cognito_utils import cognito_required
from auth.tenant_context import tenant_required
from database import DatabaseManager
from routes.error_responses import legacy_handle_route_errors, value_error_response
from services.module_registry import module_required
from services.parameter_service import ParameterService
from services.zzp_device_token_service import DeviceTokenService
from shared_limiter import limiter

logger = logging.getLogger(__name__)

zzp_device_bp = Blueprint("zzp_device", __name__)

DEVICE_MINT_RATE_LIMIT = "10 per hour"


def _get_service() -> DeviceTokenService:
    db = DatabaseManager()
    return DeviceTokenService(db=db, parameter_service=ParameterService(db))


# Do NOT add "OPTIONS" to ``methods``. Listing it makes Flask dispatch the browser's CORS
# preflight *through this view*, where ``@cognito_required`` (which wraps the view) rejects the
# header-less preflight with 401/403 before any in-view OPTIONS branch can run. A non-2xx
# preflight is a hard CORS failure regardless of the CORS headers on it — Safari reports it as
# "Load failed", so the pairing panel could never mint a token. Leaving OPTIONS off lets Flask
# answer the preflight itself with 200, exactly like every other /api/* route.
@zzp_device_bp.route("/api/zzp/device-tokens", methods=["POST"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("mint_device_token", "tenant")
@limiter.limit(DEVICE_MINT_RATE_LIMIT, methods=["POST"])
def mint_device_token(
    user_email, user_roles, tenant, user_tenants
) -> ResponseReturnValue:
    """Pair a device with a vehicle — returns the plaintext token exactly once."""
    data = request.get_json(silent=True) or {}
    vehicle_id = data.get("vehicle_id")
    if not isinstance(vehicle_id, int):
        return jsonify(
            {
                "success": False,
                "error": "vehicle_id is required",
                "code": "VALIDATION_FAILED",
            }
        ), 400

    try:
        result = _get_service().mint(
            tenant=tenant,
            vehicle_id=vehicle_id,
            label=data.get("label"),
            created_by=user_email,
        )
    except ValueError as ve:
        return value_error_response(ve)

    device = result["device"]
    # token_prefix + ids only in the log — never the token itself.
    logger.info(
        "device paired: id=%s prefix=%s tenant=%s vehicle=%s by=%s",
        device.get("id"),
        device.get("token_prefix"),
        tenant,
        vehicle_id,
        user_email,
    )

    return jsonify(
        {
            "success": True,
            "data": {
                "device_token_id": device.get("id"),
                "token": result["token"],
                "label": device.get("label"),
                "vehicle_id": device.get("vehicle_id"),
                "token_prefix": device.get("token_prefix"),
                "expires_at": device.get("expires_at"),
            },
        }
    ), 201


@zzp_device_bp.route("/api/zzp/device-tokens", methods=["GET"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("list_device_tokens", "tenant")
def list_device_tokens(
    user_email, user_roles, tenant, user_tenants
) -> ResponseReturnValue:
    """List this tenant's devices (never the hash, never a full token)."""
    devices = _get_service().list_devices(tenant)
    return jsonify({"success": True, "data": devices})


@zzp_device_bp.route("/api/zzp/device-tokens/<int:device_id>", methods=["DELETE"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("revoke_device_token", "tenant", "device_id")
def revoke_device_token(
    user_email, user_roles, tenant, user_tenants, device_id
) -> ResponseReturnValue:
    """Revoke a device. Idempotent; another tenant's id is a 400/404, not a leak."""
    try:
        device = _get_service().revoke(tenant, device_id, revoked_by=user_email)
    except ValueError as ve:
        return value_error_response(ve)

    logger.info(
        "device revoked: id=%s tenant=%s by=%s", device.get("id"), tenant, user_email
    )
    return jsonify({"success": True, "data": device})
