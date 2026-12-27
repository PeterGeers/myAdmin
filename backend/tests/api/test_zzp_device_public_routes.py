"""API tests for the paired-device public edge (B4b — Phase 2).

Covers R1 (device auth: one identical 401, scope, module gate) and R3 (scoped context read).
The guard under test is the real decorator: only the database, the module check and the trip
service are mocked, so the 401/403 paths are exercised end to end through a real Flask client.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/design.md §3, §7
"""

import json
import os
import sys
from unittest.mock import Mock, patch

import pytest
from flask import Flask

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from routes.zzp_device_public_routes import (
    DEVICE_HEADER,
    LAST_TRIP_SQL,
    zzp_device_public_bp,
)
from services.zzp_device_token_service import TOKEN_MARKER
from services.zzp_device_token_service import (
    DeviceTokenService as RealDeviceTokenService,
)

TENANT = "TestTenant"
VEHICLE_ID = 3

# Assembled from the real marker so this file carries no literal a scanner could read as a
# minted credential (GitGuardian false positive — same trick as the B2 API tests).
TOKEN_FIXTURE = f"{TOKEN_MARKER}fixture"
SCOPES_BOTH = json.dumps(["trips:create", "context:read"])

DEVICE_ROW = {
    "id": 11,
    "administration": TENANT,
    "vehicle_id": VEHICLE_ID,
    "label": "Van 1",
    "token_prefix": f"{TOKEN_MARKER}abcd1234",
    "scopes": SCOPES_BOTH,
    "last_used_at": None,
}


def _db(device=DEVICE_ROW, vehicles=None, trips=None, tenants=None, calls=None):
    """A DatabaseManager stand-in that dispatches on the SQL it is handed."""

    def execute_query(sql, params=None, **kwargs):
        if calls is not None:
            calls.append((sql, params))
        if "FROM zzp_device_tokens" in sql:
            return [device] if device else []
        if "FROM zzp_vehicles" in sql:
            return vehicles if vehicles is not None else []
        if "FROM zzp_trips" in sql:
            return trips if trips is not None else []
        if "FROM tenants" in sql:
            return tenants if tenants is not None else []
        return []

    return Mock(execute_query=Mock(side_effect=execute_query))


@pytest.fixture()
def client():
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(zzp_device_public_bp)
    return app.test_client()


def _get(client, token=TOKEN_FIXTURE, **patches):
    """Hit the context route with the guard's collaborators mocked."""
    ctx = {
        "DatabaseManager": Mock(return_value=patches.get("db", _db())),
        "has_module": Mock(return_value=patches.get("module", True)),
        "TripService": Mock(
            return_value=Mock(
                get_trip_categories=Mock(return_value=["Zakelijk", "Privé"]),
                get_trip_purposes=Mock(return_value=["Klantbezoek", "Woon-werk"]),
            )
        ),
    }
    with patch.multiple("routes.zzp_device_public_routes", **ctx):
        headers = {} if token is None else {DEVICE_HEADER: token}
        return client.get("/api/public/zzp/trips/context", headers=headers)


class TestDeviceAuth:
    def test_missing_header_is_401(self, client):
        response = _get(client, token=None)
        assert response.status_code == 401
        assert response.get_json()["code"] == "DEVICE_TOKEN_INVALID"

    def test_malformed_token_is_401_with_the_identical_body(self, client):
        missing = _get(client, token=None).get_json()
        malformed = _get(client, token="nonsense").get_json()
        assert malformed == missing

    def test_unknown_revoked_or_expired_all_look_identical(self, client):
        """`verify` collapses unknown/revoked/expired to None — the body must not tell them apart."""
        unknown = _get(client, token=TOKEN_FIXTURE).get_json()
        gone = _get(client, db=_db(device=None)).get_json()
        assert gone == unknown

    def test_missing_scope_is_403(self, client):
        db = _db(device=dict(DEVICE_ROW, scopes=json.dumps(["trips:create"])))
        response = _get(client, db=db)
        assert response.status_code == 403
        assert response.get_json()["code"] == "DEVICE_SCOPE_DENIED"

    def test_module_gate_is_403(self, client):
        response = _get(client, module=False)
        assert response.status_code == 403
        assert response.get_json()["code"] == "MODULE_INACTIVE"

    def test_scope_denial_logs_the_prefix_never_the_token(self, client, caplog):
        """R1.5: a log line may name `token_prefix`; the token itself must never appear."""
        import logging

        db = _db(device=dict(DEVICE_ROW, scopes=json.dumps(["trips:create"])))
        with caplog.at_level(logging.INFO, logger="routes.zzp_device_public_routes"):
            _get(client, db=db)
        assert DEVICE_ROW["token_prefix"] in caplog.text
        assert TOKEN_FIXTURE not in caplog.text

    def test_invalid_token_logs_only_a_fingerprint(self, client, caplog):
        """An unknown token has no row, so only a non-reversible fingerprint may be logged."""
        import logging

        with caplog.at_level(logging.INFO, logger="routes.zzp_device_public_routes"):
            _get(client, db=_db(device=None))
        assert "fingerprint=" in caplog.text
        assert TOKEN_FIXTURE not in caplog.text


class TestDeviceContext:
    def test_shape_and_bounded_reads(self, client):
        calls = []
        db = _db(
            vehicles=[
                {"id": VEHICLE_ID, "license_plate": "BUS-01", "start_odometer": 128000}
            ],
            trips=[{"end_odometer": 128450, "end_address": "Hoofdstraat 1, Utrecht"}],
            tenants=[{"display_name": "Testbedrijf BV"}],
            calls=calls,
        )
        response = _get(client, db=db)
        assert response.status_code == 200

        payload = response.get_json()["data"]
        # Exactly these keys — what the app's own screen renders (R3.3), no trip rows, no money.
        # `vehicles` + `route_presets` are the parity addition (approved 2026-12-11): the selector's
        # options and the one-tap cards, both scoped to the token's administration.
        assert set(payload) == {
            "vehicle",
            "vehicles",
            "route_presets",
            "last_end_odometer",
            "last_end_address",
            "tenant_name",
            "trip_categories",
            "trip_purposes",
        }
        assert set(payload["vehicle"]) == {"id", "license_plate", "start_odometer"}
        assert payload["vehicle"]["license_plate"] == "BUS-01"
        assert payload["last_end_odometer"] == 128450
        assert payload["last_end_address"] == "Hoofdstraat 1, Utrecht"
        assert payload["tenant_name"] == "Testbedrijf BV"
        assert payload["trip_categories"] == ["Zakelijk", "Privé"]

        # The selector's options — the same shape the app's vehicle list uses, and active-only.
        assert payload["vehicles"] == [
            {"id": VEHICLE_ID, "license_plate": "BUS-01", "start_odometer": 128000}
        ]
        vehicle_reads = [sql for sql, _ in calls if "FROM zzp_vehicles" in sql]
        assert len(vehicle_reads) == 2  # the token's vehicle + the selector's options
        for sql in vehicle_reads:
            assert "administration = %s" in sql
        # Only the selector's options filter on `is_active` — the token's own vehicle is by id.
        assert len([sql for sql in vehicle_reads if "is_active = TRUE" in sql]) == 1

        # Route presets come from the app's own service (same tenant-scoped query shape).
        assert payload["route_presets"] == []
        preset_reads = [sql for sql, _ in calls if "FROM zzp_route_presets" in sql]
        assert len(preset_reads) == 2  # auto-learned (top X) + manual
        for sql in preset_reads:
            assert "administration = %s" in sql

        # Bounded, and every read that touches tenant data scoped to the token's own tenant.
        assert 5 <= len(calls) <= 9
        for sql, params in calls:
            if "FROM zzp_device_tokens" in sql:
                continue  # keyed by the token hash, not by the tenant
            if "parameters" in sql:
                continue  # config lookup by name (+ tenant), not tenant rows
            assert params and params[0] == TENANT, sql

        assert response.headers["Cache-Control"] == "no-store"

    def test_last_trip_uses_the_app_rule(self, client):
        """Drift guard: the prefill keeps the app's 'most recent by date' rule."""
        assert "is_cancelled = FALSE" in LAST_TRIP_SQL
        assert "ORDER BY trip_date DESC, id DESC LIMIT 1" in LAST_TRIP_SQL

    def test_first_trip_falls_back_to_the_vehicle_reading(self, client):
        db = _db(
            vehicles=[
                {"id": VEHICLE_ID, "license_plate": "BUS-01", "start_odometer": 128000}
            ],
            trips=[],
            tenants=[{"display_name": "Testbedrijf BV"}],
        )
        payload = _get(client, db=db).get_json()["data"]
        assert payload["last_end_odometer"] == 128000
        assert payload["last_end_address"] is None

    def test_vehicle_gone_after_pairing_is_401(self, client):
        """A token whose vehicle no longer exists must not become a read path."""
        db = _db(vehicles=[], tenants=[{"display_name": "X"}])
        response = _get(client, db=db)
        assert response.status_code == 401
        assert response.get_json()["code"] == "DEVICE_TOKEN_INVALID"


# ── Phase 3: the create edge ─────────────────────────────────────────────────

VALID_TRIP = {
    "client_uuid": "6f1c3a9e-6f5b-4a4f-9c2e-3d1b7a8e5f01",
    "trip_date": "2026-12-11",
    "start_time": "08:15",
    "end_time": "09:02",
    "start_address": "A",
    "end_address": "B",
    "start_odometer": 128450,
    "end_odometer": 128487,
    "trip_category": "Zakelijk",
    "trip_purpose": "Klantbezoek",
}


def _created_service(trip_id=4711, distance=37, warnings=None):
    """A TripService stand-in whose create_trip answers like the real one."""
    result = {
        "success": True,
        "data": {"id": trip_id, "distance_km": distance, "end_odometer": 128487},
    }
    if warnings:
        result["warnings"] = warnings
    return Mock(create_trip=Mock(return_value=result))


def _post(
    client,
    payload=None,
    token=TOKEN_FIXTURE,
    service=None,
    db=None,
    module=True,
    raw=None,
):
    """POST /api/public/zzp/trips with the guard's collaborators mocked.

    ``DeviceTokenService`` is stubbed only to spy on ``touch`` — ``verify`` delegates to the real
    service against the mocked DB, so the 401/403 paths stay real.
    """
    service = service or _created_service()
    db = db or _db()
    real_token_service = RealDeviceTokenService(db=db)
    token_stub = Mock(verify=Mock(side_effect=real_token_service.verify), touch=Mock())
    ctx = {
        "DatabaseManager": Mock(return_value=db),
        "has_module": Mock(return_value=module),
        "TripService": Mock(return_value=service),
        "DeviceTokenService": Mock(return_value=token_stub),
    }
    headers = {} if token is None else {DEVICE_HEADER: token}
    with patch.multiple("routes.zzp_device_public_routes", **ctx):
        if raw is not None:
            response = client.post(
                "/api/public/zzp/trips",
                headers=headers,
                data=raw,
                content_type="application/json",
            )
        else:
            response = client.post(
                "/api/public/zzp/trips",
                headers=headers,
                json=payload if payload is not None else VALID_TRIP,
            )
    return response, service, token_stub


class TestDeviceCreate:
    def test_happy_path_is_201_with_a_narrow_payload(self, client):
        response, service, _ = _post(client)
        assert response.status_code == 201
        body = response.get_json()
        assert body["success"] is True
        assert set(body) == {"success", "data", "next_start_km", "warnings"}
        assert set(body["data"]) == {"trip_id", "distance_km"}
        assert body["data"] == {"trip_id": 4711, "distance_km": 37.0}
        assert body["next_start_km"] == 128487
        assert body["warnings"] == []

        # The write goes through the app's service, marked as a device write (R2.8).
        kwargs = service.create_trip.call_args.kwargs
        assert kwargs["client_uuid"] == VALID_TRIP["client_uuid"]
        assert kwargs["source"] == "device"
        assert kwargs["audit_action"] == "device_create"
        assert kwargs["created_by"] == "device:Van 1"
        # Identity is injected from the token, not taken from the body (R2.2).
        sent = service.create_trip.call_args.args[1]
        assert sent["vehicle_id"] == DEVICE_ROW["vehicle_id"]
        assert "administration" not in sent

    def test_warnings_pass_through_and_never_block(self, client):
        warnings = [{"type": "odometer_gap", "message": "Gap of 12 km detected"}]
        response, _, _ = _post(client, service=_created_service(warnings=warnings))
        assert response.status_code == 201
        assert response.get_json()["warnings"] == warnings

    def test_replay_returns_200_with_the_same_trip(self, client):
        """Property P2: a replayed payload yields exactly one row and the same trip_id."""
        row = {
            "id": 4711,
            "start_odometer": 128450,
            "end_odometer": 128487,
            "distance_km": 37,
        }
        response, service, _ = _post(client, db=_db(trips=[row]))
        assert response.status_code == 200
        body = response.get_json()
        assert body["duplicate"] is True
        assert body["data"]["trip_id"] == 4711
        service.create_trip.assert_not_called()

    def test_lost_race_on_the_unique_index_answers_as_a_replay(self, client):
        from db_exceptions import IntegrityError

        service = Mock(create_trip=Mock(side_effect=IntegrityError("duplicate")))
        row = {
            "id": 4711,
            "start_odometer": 128450,
            "end_odometer": 128487,
            "distance_km": 37,
        }
        # First probe: nothing yet (the row is created concurrently); second probe: found.
        calls = {"n": 0}

        def execute_query(sql, params=None, **kwargs):
            if "FROM zzp_device_tokens" in sql:
                return [DEVICE_ROW]
            if "FROM zzp_trips" in sql:
                calls["n"] += 1
                return [] if calls["n"] == 1 else [row]
            return []

        response, _, _ = _post(
            client,
            service=service,
            db=Mock(execute_query=Mock(side_effect=execute_query)),
        )
        assert response.status_code == 200
        assert response.get_json()["duplicate"] is True

    def test_identity_keys_and_unknown_fields_are_refused(self, client):
        """`administration`/`created_by`/`project_name` are never read from the body — nor is any
        field the edge does not know. Parity added `client_name` + `vehicle_id` to the whitelist
        (see below), so the refused set is now the identity keys and anything unknown."""
        for extra in (
            {"project_name": "X"},
            {"administration": "Other"},
            {"created_by": "device:someone"},
            {"trip_distance_km": 12},
        ):
            response, service, _ = _post(client, payload={**VALID_TRIP, **extra})
            assert response.status_code == 400
            body = response.get_json()
            assert body["code"] == "VALIDATION_FAILED"
            assert body["errors"] == sorted(extra)
            service.create_trip.assert_not_called()

    def test_client_name_and_vehicle_id_follow_the_app(self, client):
        """The device posts the app's own body: the Klant field and the selector's vehicle are
        accepted, and the vehicle is checked against the token's administration (below)."""
        calls = []
        response, service, _ = _post(
            client,
            db=_db(vehicles=[{"id": VEHICLE_ID}], calls=calls),
            payload={**VALID_TRIP, "client_name": "Acme BV", "vehicle_id": VEHICLE_ID},
        )
        assert response.status_code == 201
        sent = service.create_trip.call_args.args[1]
        assert sent["client_name"] == "Acme BV"
        assert sent["vehicle_id"] == VEHICLE_ID
        # The ownership check is scoped to the token's tenant and to active vehicles.
        ownership = [
            (sql, params)
            for sql, params in calls
            if "FROM zzp_vehicles" in sql
            and "WHERE administration = %s AND id = %s" in sql
        ]
        assert len(ownership) == 1
        assert ownership[0][1] == (TENANT, VEHICLE_ID)

    def test_vehicle_of_another_administration_is_refused(self, client):
        """A body-supplied vehicle that the token's administration does not own never becomes a write."""
        response, service, _ = _post(
            client,
            db=_db(vehicles=[]),
            payload={**VALID_TRIP, "vehicle_id": 999},
        )
        assert response.status_code == 400
        assert response.get_json()["code"] == "VALIDATION_FAILED"
        service.create_trip.assert_not_called()

    def test_vehicle_without_the_token_falls_back_to_the_tokens_vehicle(self, client):
        """Older clients (and the offline queue) send no vehicle at all: the token's vehicle applies."""
        response, service, _ = _post(client, payload={**VALID_TRIP})
        assert response.status_code == 201
        sent = service.create_trip.call_args.args[1]
        assert sent["vehicle_id"] == DEVICE_ROW["vehicle_id"]
        assert "administration" not in sent

    def test_body_over_the_cap_never_reaches_the_parser(self, client):
        """Property P4: a >8 KiB body is refused before json.loads ever runs."""
        real_loads = json.loads
        seen = []

        def spy(raw, *args, **kwargs):
            seen.append(raw)
            return real_loads(raw, *args, **kwargs)

        big = "x" * 9000
        with patch("routes.zzp_device_public_routes.json.loads", side_effect=spy):
            response, service, _ = _post(client, raw='{"notes": "' + big + '"}')
        assert response.status_code == 413
        assert response.get_json()["code"] == "PAYLOAD_TOO_LARGE"
        # (the guard legitimately parses the token row's `scopes`; the oversized BODY must not appear)
        assert not [item for item in seen if len(str(item)) > 8192], (
            "the oversized body reached the JSON parser"
        )
        service.create_trip.assert_not_called()

    def test_client_uuid_must_be_a_uuid4(self, client):
        for bad in (None, "", "not-a-uuid", "6f1c3a9e-6f5b-1a4f-9c2e-3d1b7a8e5f01"):
            payload = {k: v for k, v in VALID_TRIP.items() if k != "client_uuid"}
            if bad is not None:
                payload["client_uuid"] = bad
            response, service, _ = _post(client, payload=payload)
            assert response.status_code == 400, bad
            assert response.get_json()["code"] == "CLIENT_UUID_INVALID"
            service.create_trip.assert_not_called()

    def test_invalid_json_is_400(self, client):
        response, _, _ = _post(client, raw="{not json")
        assert response.status_code == 400
        assert response.get_json()["code"] == "VALIDATION_FAILED"

    def test_field_validation_failure_is_400(self, client):
        service = Mock(
            create_trip=Mock(side_effect=ValueError("end_odometer must be greater"))
        )
        response, _, _ = _post(client, service=service)
        assert response.status_code == 400
        assert response.get_json()["code"] == "VALIDATION_FAILED"

    def test_domain_error_message_is_passed_through_safely(self, client):
        from domain_errors import ValidationError

        service = Mock(
            create_trip=Mock(side_effect=ValidationError("trip_category is required"))
        )
        response, _, _ = _post(client, service=service)
        assert response.status_code == 400
        assert response.get_json()["error"] == "trip_category is required"

    def test_missing_scope_is_403_and_nothing_is_written(self, client):
        db = _db(device=dict(DEVICE_ROW, scopes=json.dumps(["context:read"])))
        response, service, _ = _post(client, db=db)
        assert response.status_code == 403
        assert response.get_json()["code"] == "DEVICE_SCOPE_DENIED"
        service.create_trip.assert_not_called()

    def test_success_records_use_on_the_token(self, client):
        response, _, token_service = _post(client)
        assert response.status_code == 201
        token_service.touch.assert_called_once_with(DEVICE_ROW["id"])
