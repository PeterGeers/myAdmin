"""ZZP device public routes (B4b — the paired-device edge).

Public endpoints authenticated **only** by the ``X-Device-Token`` header. There is no session,
no Cognito and no tenant header here: the credential *is* the identity (design DD1/D2), so the
tenant and vehicle always come from the token, never from the body.

- ``GET  /api/public/zzp/trips/context``  prefill without a ledger read (Phase 2)
- ``POST /api/public/zzp/trips``          create a trip, idempotent by ``client_uuid`` (Phase 3)

Fail-closed and oracle-free: a missing, malformed, unknown, revoked or expired token all answer
the same ``401`` body. Only ``token_prefix`` (as resolved from the row) is ever logged.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/{requirements,design}.md §2–§4, §10
"""

import functools
import hashlib
import json
import logging
import os
import re

from flask import Blueprint, g, jsonify, request
from flask.typing import ResponseReturnValue

from database import DatabaseManager
from db_exceptions import IntegrityError
from domain_errors import DomainError
from services.module_registry import has_module
from services.parameter_service import ParameterService
from services.zzp_device_token_service import DeviceTokenService
from services.zzp_route_preset_service import RoutePresetService
from services.zzp_trip_service import TripService
from shared_limiter import limiter

logger = logging.getLogger(__name__)

zzp_device_public_bp = Blueprint("zzp_device_public", __name__)

DEVICE_HEADER = "X-Device-Token"
MODULE_NAME = "ZZP"
DEVICE_CONTEXT_RATE_LIMIT = os.getenv("DEVICE_CONTEXT_RATE_LIMIT", "120 per hour")

# ONE body for every authentication failure — a caller must not be able to tell missing from
# unknown, revoked or expired (R1.3).
TOKEN_INVALID_CODE = "DEVICE_TOKEN_INVALID"
TOKEN_INVALID_MESSAGE = "Device token is invalid"


def error_body(code: str, message: str, status: int) -> tuple[ResponseReturnValue, int]:
    """The edge's error envelope: ``{success, error, code}`` with an explicit status."""
    return jsonify({"success": False, "error": message, "code": code}), status


def device_rate_key() -> str:
    """Throttle per token, falling back to the client address (design D4, per process)."""
    return request.headers.get(DEVICE_HEADER) or (request.remote_addr or "unknown")


def token_fingerprint(token: str) -> str:
    """Short, non-reversible marker for log lines — never the token itself (R1.5)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:8]


def _scopes(row: dict) -> list[str]:
    """The row's scopes: a JSON column, so it can arrive as str, bytes or already a list."""
    raw = row.get("scopes")
    if isinstance(raw, (list, tuple)):
        return [str(scope) for scope in raw]
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except ValueError:
            return []
        if isinstance(parsed, list):
            return [str(scope) for scope in parsed]
    return []


def device_token_required(required_scope: str):
    """Authenticate a public device route and enforce exactly one scope.

    Order matters and is part of the contract: token validity (``401``, one body) → scope
    (``403``) → module active for the token's tenant (``403``). ``g.device`` carries the
    resolved context so the view never re-reads or re-derives the tenant.
    """

    def decorator(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            token = request.headers.get(DEVICE_HEADER, "")
            if not token:
                return error_body(TOKEN_INVALID_CODE, TOKEN_INVALID_MESSAGE, 401)

            db = DatabaseManager()
            row = DeviceTokenService(db=db).verify(token)
            if not row:
                logger.info(
                    "device auth rejected: fingerprint=%s route=%s",
                    token_fingerprint(token),
                    request.path,
                )
                return error_body(TOKEN_INVALID_CODE, TOKEN_INVALID_MESSAGE, 401)

            if required_scope not in _scopes(row):
                logger.info(
                    "device scope denied: id=%s prefix=%s needed=%s",
                    row.get("id"),
                    row.get("token_prefix"),
                    required_scope,
                )
                return error_body(
                    "DEVICE_SCOPE_DENIED", "This device may not do that", 403
                )

            administration = row["administration"]
            if not has_module(db, administration, MODULE_NAME):
                return error_body(
                    "MODULE_INACTIVE",
                    f"Module {MODULE_NAME} is not active for this administration",
                    403,
                )

            g.device = {
                "id": row.get("id"),
                "administration": administration,
                "vehicle_id": row.get("vehicle_id"),
                "label": row.get("label"),
                "token_prefix": row.get("token_prefix"),
            }
            return view(*args, **kwargs)

        return wrapper

    return decorator


# The app's own "most recent trip by date" rule, as used by the quick entry through
# `list_trips({vehicle_id, limit: 1})`: non-cancelled, `trip_date DESC, id DESC`
# (services/zzp_trip_query_service.py). Kept as a targeted SELECT so the context read stays a
# bounded query and cannot leak other trip fields (R3.3); a test pins this ordering.
LAST_TRIP_SQL = (
    "SELECT end_odometer, end_address FROM zzp_trips "
    "WHERE administration = %s AND vehicle_id = %s AND is_cancelled = FALSE "
    "ORDER BY trip_date DESC, id DESC LIMIT 1"
)


@zzp_device_public_bp.route("/api/public/zzp/trips/context", methods=["GET"])
@device_token_required("context:read")
@limiter.limit(DEVICE_CONTEXT_RATE_LIMIT, key_func=device_rate_key, methods=["GET"])
def device_trip_context() -> ResponseReturnValue:
    """Prefill for the paired phone: what the **same** Quick Trip screen needs to render.

    The device screen is the app's screen, so this read supplies what that screen shows: the token's
    vehicle (default), the tenant's active vehicles (the selector), the tenant's route presets (the
    one-tap cards), the last reading/address and the lists. Bounded reads only, scoped to the token's
    administration — no trip rows, no monetary field, `Cache-Control: no-store` (R3).
    """
    device = g.device
    tenant = device["administration"]
    vehicle_id = int(device["vehicle_id"])

    db = DatabaseManager()

    vehicle_rows = db.execute_query(
        "SELECT id, license_plate, start_odometer FROM zzp_vehicles "
        "WHERE administration = %s AND id = %s",
        (tenant, vehicle_id),
    )
    if not vehicle_rows:
        # A token for a vehicle that no longer exists must not become a read path.
        return error_body(TOKEN_INVALID_CODE, TOKEN_INVALID_MESSAGE, 401)
    vehicle = vehicle_rows[0]

    last_rows = db.execute_query(LAST_TRIP_SQL, (tenant, vehicle_id))
    last = last_rows[0] if last_rows else None

    tenant_rows = db.execute_query(
        "SELECT display_name FROM tenants WHERE administration = %s", (tenant,)
    )
    trip_service = TripService(db=db, parameter_service=ParameterService(db))

    # Parity (approved 2026-12-11): the device renders the app's screen, so the payload carries the
    # two things that screen shows and cannot read without a session — the tenant's active vehicles
    # (the selector) and its route presets (the one-tap cards). Both stay bounded and token-scoped.
    vehicle_rows_all = db.execute_query(
        "SELECT id, license_plate, start_odometer FROM zzp_vehicles "
        "WHERE administration = %s AND is_active = TRUE "
        "ORDER BY is_active DESC, license_plate",
        (tenant,),
    )
    route_presets = RoutePresetService(db, ParameterService(db)).get_suggestions(tenant)

    payload = {
        "vehicle": {
            "id": vehicle.get("id"),
            "license_plate": vehicle.get("license_plate"),
            "start_odometer": vehicle.get("start_odometer"),
        },
        "vehicles": [
            {
                "id": row.get("id"),
                "license_plate": row.get("license_plate"),
                "start_odometer": row.get("start_odometer"),
            }
            for row in vehicle_rows_all
        ],
        "route_presets": route_presets,
        "last_end_odometer": (
            last.get("end_odometer") if last else vehicle.get("start_odometer")
        ),
        "last_end_address": last.get("end_address") if last else None,
        "tenant_name": tenant_rows[0].get("display_name") if tenant_rows else tenant,
        "trip_categories": trip_service.get_trip_categories(tenant),
        "trip_purposes": trip_service.get_trip_purposes(tenant),
    }

    response = jsonify({"success": True, "data": payload})
    response.headers["Cache-Control"] = "no-store"
    return response


# ── Phase 3: create a trip ───────────────────────────────────────────────────
# The device posts the **same body as the app** (parity approved 2026-12-11): `client_name` (the Klant
# field) and `vehicle_id` (the selector, validated against the token's administration below) are part
# of the whitelist. Identity keys are still refused outright, and anything else is refused rather than
# silently dropped, so a caller cannot smuggle a field through.
PROTECTED_KEYS = ("administration", "created_by", "project_name")
ALLOWED_FIELDS = (
    "client_uuid",
    "trip_date",
    "start_time",
    "end_time",
    "start_address",
    "end_address",
    "start_odometer",
    "end_odometer",
    "trip_category",
    "trip_purpose",
    "route_description",
    "client_name",
    "vehicle_id",
    "notes",
)
_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

DEVICE_CREATE_RATE_LIMIT = os.getenv(
    "DEVICE_CREATE_RATE_LIMIT", "120 per hour;20 per minute"
)
DEVICE_MAX_BODY_BYTES = int(os.getenv("DEVICE_MAX_BODY_BYTES", "8192"))

REPLAY_SQL = (
    "SELECT id, start_odometer, end_odometer, distance_km FROM zzp_trips "
    "WHERE administration = %s AND client_uuid = %s"
)


def _as_number(value: object) -> float | None:
    """MySQL hands back Decimal (and sometimes bytes) — neither is JSON-friendly."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _validation_error(exc: Exception) -> tuple[ResponseReturnValue, int]:
    """The app's own caller-safety rule: a DomainError's explicit message, generic otherwise."""
    message = exc.message if isinstance(exc, DomainError) else "Trip data is not valid"
    return (
        jsonify(
            {
                "success": False,
                "code": "VALIDATION_FAILED",
                "error": message,
                "errors": [message],
            }
        ),
        400,
    )


def _duplicate_response(row: dict) -> tuple[ResponseReturnValue, int]:
    """A replay answers 200 with the SAME trip — never a second row (R2.7)."""
    return (
        jsonify(
            {
                "success": True,
                "duplicate": True,
                "data": {
                    "trip_id": row.get("id"),
                    "distance_km": _as_number(row.get("distance_km")),
                },
                "next_start_km": row.get("end_odometer"),
                "warnings": [],
            }
        ),
        200,
    )


@zzp_device_public_bp.route("/api/public/zzp/trips", methods=["POST"])
@device_token_required("trips:create")
@limiter.limit(DEVICE_CREATE_RATE_LIMIT, key_func=device_rate_key, methods=["POST"])
def create_device_trip() -> ResponseReturnValue:
    """Create a trip from a paired phone — idempotent by ``client_uuid``.

    Order is the contract (design §3.2): cap **before** parsing → whitelist → UUIDv4 → replay probe →
    the app's own service (same validation, same audit path) → touch + one structured log line.
    """
    device = g.device
    tenant = device["administration"]
    created_by = f"device:{device.get('label') or device.get('id')}"

    # Cap before the JSON parser runs at all (property P4).
    if (
        request.content_length is not None
        and request.content_length > DEVICE_MAX_BODY_BYTES
    ):
        return error_body("PAYLOAD_TOO_LARGE", "Request body is too large", 413)
    raw = request.get_data(cache=True)
    if len(raw) > DEVICE_MAX_BODY_BYTES:
        return error_body("PAYLOAD_TOO_LARGE", "Request body is too large", 413)

    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return error_body("VALIDATION_FAILED", "Request body must be valid JSON", 400)
    if not isinstance(body, dict):
        return error_body(
            "VALIDATION_FAILED", "Request body must be a JSON object", 400
        )

    offenders = sorted({key for key in body if key not in ALLOWED_FIELDS})
    if offenders:
        return (
            jsonify(
                {
                    "success": False,
                    "code": "VALIDATION_FAILED",
                    "error": "Unsupported field(s) for a device create",
                    "errors": offenders,
                }
            ),
            400,
        )

    client_uuid = body.get("client_uuid")
    if not isinstance(client_uuid, str) or not _UUID4.match(client_uuid):
        return error_body("CLIENT_UUID_INVALID", "client_uuid must be a UUIDv4", 400)

    db = DatabaseManager()
    trip_service = TripService(db=db, parameter_service=ParameterService(db))

    # Replay probe (property P2): the same payload returns the first trip, never a second row.
    found = db.execute_query(REPLAY_SQL, (tenant, client_uuid))
    if found:
        return _duplicate_response(found[0])

    trip_data = {key: value for key, value in body.items() if key != "client_uuid"}
    # The form carries the vehicle selector, so the body may name a vehicle — but only one of the
    # token's own administration and only an active one; anything else is refused here rather than
    # trusted. Absent (or older clients that never sent it), the token's vehicle applies. Identity
    # keys (`administration`, `created_by`) are never read from the body (property P1).
    requested_vehicle = trip_data.pop("vehicle_id", None)
    if requested_vehicle is None:
        trip_data["vehicle_id"] = device["vehicle_id"]
    else:
        try:
            requested_vehicle = int(requested_vehicle)
        except (TypeError, ValueError):
            return error_body("VALIDATION_FAILED", "vehicle_id must be an integer", 400)
        owned = db.execute_query(
            "SELECT id FROM zzp_vehicles "
            "WHERE administration = %s AND id = %s AND is_active = TRUE",
            (tenant, requested_vehicle),
        )
        if not owned:
            return error_body(
                "VALIDATION_FAILED", "Unknown vehicle for this administration", 400
            )
        trip_data["vehicle_id"] = requested_vehicle
    try:
        result = trip_service.create_trip(
            tenant,
            trip_data,
            created_by=created_by,
            client_uuid=client_uuid,
            source="device",
            audit_action="device_create",
        )
    except IntegrityError:
        # Lost the race to the unique index — the row exists, so answer as a replay.
        found = db.execute_query(REPLAY_SQL, (tenant, client_uuid))
        if found:
            return _duplicate_response(found[0])
        return error_body("VALIDATION_FAILED", "Trip could not be stored", 400)
    except ValueError as exc:
        return _validation_error(exc)

    # Record use (best effort) + one structured line. Never the token: prefix only.
    try:
        DeviceTokenService(db=db).touch(device["id"])
    except Exception as exc:  # pragma: no cover - the write already succeeded
        logger.warning("device touch failed for id=%s: %s", device.get("id"), exc)

    trip = result.get("data") or {}
    logger.info(
        "device trip created: token_prefix=%s tenant=%s vehicle=%s trip_id=%s",
        device.get("token_prefix"),
        tenant,
        trip_data.get("vehicle_id"),
        trip.get("id"),
    )

    return (
        jsonify(
            {
                "success": True,
                "data": {
                    "trip_id": trip.get("id"),
                    "distance_km": _as_number(trip.get("distance_km")),
                },
                "next_start_km": trip.get(
                    "end_odometer", trip_data.get("end_odometer")
                ),
                "warnings": result.get("warnings", []),
            }
        ),
        201,
    )
