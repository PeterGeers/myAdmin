"""API tests for the paired-device public edge (B4b — Phase 2).

Covers R1 (device auth: one identical 401, scope, module gate) and R3 (scoped context read).
The guard under test is the real decorator: only the database, the module check and the trip
service are mocked, so the 401/403 paths are exercised end to end through a real Flask client.

Reference: .kiro/specs/ZZP/rittenregistratie-device-edge/design.md §3, §7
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
        # Exactly these keys — nothing about other vehicles, trips or money (R3.3).
        assert set(payload) == {
            "vehicle",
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

        # Bounded, and every tenant read scoped to the token's own tenant.
        assert 3 <= len(calls) <= 5
        for sql, params in calls:
            if "FROM zzp_device_tokens" in sql:
                continue  # keyed by the token hash, not by the tenant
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
