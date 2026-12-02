"""
ZZP Trip Routes: Vehicle, trip, and route preset management endpoints.

Provides CRUD endpoints for vehicles, trips, and route presets in the
Rittenregistratie module. Import/export/billing endpoints are in
zzp_trip_import_export_routes.py.

Reference: .kiro/specs/ZZP/rittenregistratie/design.md §3.1, §3.2, §3.5
"""

from flask import Blueprint, jsonify, request
from flask.typing import ResponseReturnValue

from auth.cognito_utils import cognito_required
from auth.tenant_context import tenant_required
from database import DatabaseManager
from routes.error_responses import legacy_handle_route_errors
from services.module_registry import module_required
from services.parameter_service import ParameterService
from services.zzp_route_preset_service import RoutePresetService
from services.zzp_trip_service import TripService
from services.zzp_vehicle_service import VehicleService

zzp_trip_bp = Blueprint("zzp_trip", __name__)


def _get_vehicle_service() -> VehicleService:
    db = DatabaseManager()
    param_svc = ParameterService(db)
    return VehicleService(db=db, parameter_service=param_svc)


def _get_trip_service() -> TripService:
    db = DatabaseManager()
    param_svc = ParameterService(db)
    return TripService(db=db, parameter_service=param_svc)


def _get_route_preset_service() -> RoutePresetService:
    db = DatabaseManager()
    param_svc = ParameterService(db)
    return RoutePresetService(db=db, parameter_service=param_svc)


# ── Vehicle Endpoints (Design §3.1) ────────────────────────


@zzp_trip_bp.route("/api/zzp/vehicles", methods=["GET"])
@cognito_required(required_permissions=["zzp_read"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("list_vehicles", "tenant")
def list_vehicles(user_email, user_roles, tenant, user_tenants) -> ResponseReturnValue:
    """List vehicles for the tenant, optionally filtered by is_active."""
    svc = _get_vehicle_service()
    is_active_param = request.args.get("is_active")
    if is_active_param is not None:
        active_only = is_active_param.lower() == "true"
    else:
        active_only = True
    vehicles = svc.list_vehicles(tenant, active_only=active_only)
    return jsonify({"success": True, "data": vehicles})


@zzp_trip_bp.route("/api/zzp/vehicles", methods=["POST"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("create_vehicle", "tenant")
def create_vehicle(user_email, user_roles, tenant, user_tenants) -> ResponseReturnValue:
    """Create a new vehicle."""
    try:
        svc = _get_vehicle_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400
        vehicle = svc.create_vehicle(tenant, data, created_by=user_email)
        return jsonify({"success": True, "data": vehicle}), 201
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/vehicles/<int:vehicle_id>", methods=["PUT"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("update_vehicle", "tenant", "vehicle_id")
def update_vehicle(
    user_email, user_roles, tenant, user_tenants, vehicle_id
) -> ResponseReturnValue:
    """Update an existing vehicle."""
    try:
        svc = _get_vehicle_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400
        vehicle = svc.update_vehicle(tenant, vehicle_id, data)
        return jsonify({"success": True, "data": vehicle})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/vehicles/<int:vehicle_id>", methods=["DELETE"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("deactivate_vehicle", "tenant", "vehicle_id")
def deactivate_vehicle(
    user_email, user_roles, tenant, user_tenants, vehicle_id
) -> ResponseReturnValue:
    """Soft-delete a vehicle (set is_active = false)."""
    try:
        svc = _get_vehicle_service()
        svc.deactivate_vehicle(tenant, vehicle_id)
        return jsonify(
            {"success": True, "data": {"id": vehicle_id, "is_active": False}}
        )
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


# ── Trip Endpoints (Design §3.2) ───────────────────────────


@zzp_trip_bp.route("/api/zzp/trips", methods=["GET"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("list_trips", "tenant")
def list_trips(user_email, user_roles, tenant, user_tenants) -> ResponseReturnValue:
    """List trips with filtering and pagination.

    Query params: vehicle_id, date_from, date_to, trip_category,
                  is_gap_fill, limit, offset
    """
    try:
        svc = _get_trip_service()

        # Build filters dict from query params
        filters = {}
        if request.args.get("vehicle_id"):
            filters["vehicle_id"] = request.args.get("vehicle_id")
        if request.args.get("date_from"):
            filters["date_from"] = request.args.get("date_from")
        if request.args.get("date_to"):
            filters["date_to"] = request.args.get("date_to")
        if request.args.get("trip_category"):
            filters["trip_category"] = request.args.get("trip_category")
        if request.args.get("is_gap_fill") is not None:
            filters["is_gap_fill"] = (
                request.args.get("is_gap_fill", "").lower() == "true"
            )
        if request.args.get("limit"):
            filters["limit"] = request.args.get("limit")
        if request.args.get("offset"):
            filters["offset"] = request.args.get("offset")

        result = svc.list_trips(tenant, filters=filters)
        return jsonify(
            {"success": True, "data": result["data"], "total": result["total"]}
        )
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips", methods=["POST"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("create_trip", "tenant")
def create_trip(user_email, user_roles, tenant, user_tenants) -> ResponseReturnValue:
    """Create a new trip record. Includes gap warnings if odometer gap detected."""
    try:
        svc = _get_trip_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400
        result = svc.create_trip(tenant, data, created_by=user_email)

        # Build response — pass through warnings and gap_fill_offer if present
        response = {"success": True, "data": result["data"]}
        if "warnings" in result:
            response["warnings"] = result["warnings"]
        if "gap_fill_offer" in result:
            response["gap_fill_offer"] = result["gap_fill_offer"]

        return jsonify(response), 201
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips/gap-fill", methods=["POST"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("create_gap_fill", "tenant")
def create_gap_fill(
    user_email, user_roles, tenant, user_tenants
) -> ResponseReturnValue:
    """Accept a gap-fill suggestion to fill an odometer gap between trips."""
    try:
        svc = _get_trip_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400

        # Validate required fields
        required_fields = [
            "vehicle_id",
            "trip_date",
            "start_odometer",
            "end_odometer",
            "start_address",
            "end_address",
            "trip_category",
            "trip_purpose",
        ]
        missing = [f for f in required_fields if f not in data or data[f] is None]
        if missing:
            return jsonify(
                {
                    "success": False,
                    "error": f"Missing required fields: {', '.join(missing)}",
                }
            ), 400

        result = svc.create_gap_fill(tenant, data, user_email)
        return jsonify({"success": True, "data": result}), 201
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips/gaps", methods=["GET"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("list_gaps", "tenant")
def list_gaps(user_email, user_roles, tenant, user_tenants) -> ResponseReturnValue:
    """List unresolved gap-fill entries (purpose = 'Niet geregistreerd').

    Optional query param: vehicle_id (int) — filter by vehicle.
    Reference: Design §3.4
    """
    try:
        svc = _get_trip_service()
        vehicle_id = request.args.get("vehicle_id")
        gaps = svc.get_unresolved_gaps(tenant, vehicle_id=vehicle_id)
        return jsonify({"success": True, "data": gaps})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips/summary", methods=["GET"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("get_trip_summary", "tenant")
def get_trip_summary(
    user_email, user_roles, tenant, user_tenants
) -> ResponseReturnValue:
    """Get yearly trip summary with category totals and monthly breakdown.

    Required query params: vehicle_id (int), year (int).

    Reference: Design §3.4 GET /api/zzp/trips/summary
    """
    try:
        vehicle_id = request.args.get("vehicle_id")
        year = request.args.get("year")

        if not vehicle_id or not year:
            return jsonify(
                {
                    "success": False,
                    "error": "vehicle_id and year query parameters are required",
                }
            ), 400

        svc = _get_trip_service()
        summary = svc.get_summary(tenant, int(vehicle_id), int(year))
        return jsonify({"success": True, "data": summary})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips/<int:trip_id>", methods=["GET"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("get_trip", "tenant", "trip_id")
def get_trip(
    user_email, user_roles, tenant, user_tenants, trip_id
) -> ResponseReturnValue:
    """Get a single trip by ID."""
    try:
        svc = _get_trip_service()
        trip = svc.get_trip(tenant, trip_id)
        if trip is None:
            return jsonify({"success": False, "error": "Trip not found"}), 404
        return jsonify({"success": True, "data": trip})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips/<int:trip_id>", methods=["PUT"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("update_trip", "tenant", "trip_id")
def update_trip(
    user_email, user_roles, tenant, user_tenants, trip_id
) -> ResponseReturnValue:
    """Update/correct a trip. Requires correction_reason. Increments version, writes audit log.

    Reference: Design §3.2 PUT /api/zzp/trips/{id}
    """
    try:
        svc = _get_trip_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400

        correction_reason = data.pop("correction_reason", None)
        if not correction_reason:
            return jsonify(
                {"success": False, "error": "correction_reason is required"}
            ), 400

        trip = svc.update_trip(
            tenant, trip_id, data, correction_reason, updated_by=user_email
        )
        return jsonify({"success": True, "data": trip})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips/<int:trip_id>", methods=["DELETE"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("cancel_trip", "tenant", "trip_id")
def cancel_trip(
    user_email, user_roles, tenant, user_tenants, trip_id
) -> ResponseReturnValue:
    """Soft-cancel a trip (sets is_cancelled = true). Requires cancel_reason.

    Reference: Design §3.2 DELETE /api/zzp/trips/{id}
    """
    try:
        svc = _get_trip_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400

        cancel_reason = data.get("cancel_reason")
        if not cancel_reason:
            return jsonify(
                {"success": False, "error": "cancel_reason is required"}
            ), 400

        svc.cancel_trip(tenant, trip_id, cancel_reason, cancelled_by=user_email)
        return jsonify({"success": True, "data": {"id": trip_id, "is_cancelled": True}})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/trips/<int:trip_id>/history", methods=["GET"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("get_trip_history", "tenant", "trip_id")
def get_trip_history(
    user_email, user_roles, tenant, user_tenants, trip_id
) -> ResponseReturnValue:
    """Get correction audit trail for a trip.

    Reference: Design §3.2 GET /api/zzp/trips/{id}/history
    """
    try:
        svc = _get_trip_service()
        history = svc.get_trip_history(tenant, trip_id)
        return jsonify({"success": True, "data": history})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


# ── Route Preset Endpoints (Design §3.5) ──────────────────


@zzp_trip_bp.route("/api/zzp/route-presets", methods=["GET"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("list_route_presets", "tenant")
def list_route_presets(
    user_email, user_roles, tenant, user_tenants
) -> ResponseReturnValue:
    """List route presets (top X by usage in last 6 months + manual presets)."""
    svc = _get_route_preset_service()
    presets = svc.get_suggestions(tenant)
    return jsonify({"success": True, "data": presets})


@zzp_trip_bp.route("/api/zzp/route-presets", methods=["POST"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("create_route_preset", "tenant")
def create_route_preset(
    user_email, user_roles, tenant, user_tenants
) -> ResponseReturnValue:
    """Create a manual route preset."""
    try:
        svc = _get_route_preset_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400
        preset = svc.create_preset(tenant, data)
        return jsonify({"success": True, "data": preset}), 201
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/route-presets/<int:preset_id>", methods=["PUT"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("update_route_preset", "tenant", "preset_id")
def update_route_preset(
    user_email, user_roles, tenant, user_tenants, preset_id
) -> ResponseReturnValue:
    """Update a route preset's defaults."""
    try:
        svc = _get_route_preset_service()
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "Request body required"}), 400
        preset = svc.update_preset(tenant, preset_id, data)
        return jsonify({"success": True, "data": preset})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@zzp_trip_bp.route("/api/zzp/route-presets/<int:preset_id>", methods=["DELETE"])
@cognito_required(required_permissions=["zzp_crud"])
@tenant_required()
@module_required("ZZP")
@legacy_handle_route_errors("delete_route_preset", "tenant", "preset_id")
def delete_route_preset(
    user_email, user_roles, tenant, user_tenants, preset_id
) -> ResponseReturnValue:
    """Delete a route preset."""
    try:
        svc = _get_route_preset_service()
        svc.delete_preset(tenant, preset_id)
        return jsonify({"success": True, "data": {"id": preset_id, "deleted": True}})
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
