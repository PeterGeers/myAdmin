"""End-to-end flow for the paired-device edge (B4b — Phase 3.4).

Pairs a device with B2's own service for a scratch tenant, then drives the public edge through a real
Flask test client against the local Docker MySQL:

    pair → context → create → replay → revoke → create again (401)

Real route + real services + real MySQL; only the app shell is minimal (the device edge needs no
session, so no Cognito is involved). Self-skips when no database is reachable — CI has no MySQL
(steering `42`) — and cleans up everything it creates.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/design.md §8, tasks 3.4
"""

import os
import sys
import uuid

import pytest
from flask import Flask

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from database import DatabaseManager
from routes.zzp_device_public_routes import (
    DEVICE_HEADER,
    zzp_device_public_bp,
)
from services.zzp_device_token_service import DeviceTokenService

TENANT = "ZZP_EDGE_IT"
PLATE = "EDGE-IT-1"

INSERT_VEHICLE = """
INSERT INTO zzp_vehicles
  (administration, license_plate, vehicle_type, start_odometer, start_date, is_active, created_by)
VALUES (%s, %s, 'business', 128000, '2026-01-01', 1, 'integration-test')
"""

CLEANUP = (
    "DELETE FROM zzp_trip_audit WHERE administration = %s",
    "DELETE FROM zzp_trips WHERE administration = %s",
    "DELETE FROM zzp_device_tokens WHERE administration = %s",
    "DELETE FROM zzp_vehicles WHERE administration = %s",
    "DELETE FROM tenant_modules WHERE administration = %s AND module_name = 'ZZP'",
)


def _cleanup(db) -> None:
    for statement in CLEANUP:
        db.execute_query(statement, (TENANT,), fetch=False, commit=True)


@pytest.fixture()
def db():
    manager = DatabaseManager()
    try:
        manager.execute_query("SELECT 1")
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"local Docker MySQL not reachable: {exc}")
    _cleanup(manager)
    yield manager
    _cleanup(manager)


@pytest.fixture()
def client():
    app = Flask(__name__)
    app.register_blueprint(zzp_device_public_bp)
    return app.test_client()


def _payload(client_uuid: str) -> dict:
    return {
        "client_uuid": client_uuid,
        "trip_date": "2026-12-11",
        "start_time": "08:15",
        "end_time": "09:02",
        "start_address": "Kantoor",
        "end_address": "Klant",
        "start_odometer": 128000,
        "end_odometer": 128037,
        "trip_category": "Zakelijk",
        "trip_purpose": "Klantbezoek",
    }


def _pair(db) -> tuple[int, str]:
    """Create the scratch vehicle + module entitlement, then mint a real device token."""
    db.execute_query(INSERT_VEHICLE, (TENANT, PLATE), fetch=False, commit=True)
    vehicle_id = db.execute_query(
        "SELECT id FROM zzp_vehicles WHERE administration = %s AND license_plate = %s",
        (TENANT, PLATE),
    )[0]["id"]
    db.execute_query(
        "INSERT INTO tenant_modules (administration, module_name, is_active) VALUES (%s, 'ZZP', 1)",
        (TENANT,),
        fetch=False,
        commit=True,
    )
    minted = DeviceTokenService(db=db).mint(
        TENANT, vehicle_id, label="IT device", created_by="integration-test"
    )
    return vehicle_id, minted["token"]


def test_pair_context_create_replay_revoke(db, client):
    """The whole device journey, against the real database."""
    _, token = _pair(db)
    headers = {DEVICE_HEADER: token}

    # 1. context: the phone prefills from the token's own vehicle.
    context = client.get("/api/public/zzp/trips/context", headers=headers)
    assert context.status_code == 200, context.get_json()
    payload = context.get_json()["data"]
    assert payload["vehicle"]["license_plate"] == PLATE
    assert (
        payload["last_end_odometer"] == 128000
    )  # no trips yet: the vehicle's own reading
    assert payload["last_end_address"] is None
    assert payload["trip_categories"] and payload["trip_purposes"]
    assert context.headers["Cache-Control"] == "no-store"

    # 2. create: 201, and the row is marked as a device write with a device audit action.
    client_uuid = str(uuid.uuid4())
    created = client.post(
        "/api/public/zzp/trips", headers=headers, json=_payload(client_uuid)
    )
    assert created.status_code == 201, created.get_json()
    body = created.get_json()
    trip_id = body["data"]["trip_id"]
    assert body["data"]["distance_km"] == 37.0
    assert body["next_start_km"] == 128037

    stored = db.execute_query(
        "SELECT administration, source, client_uuid FROM zzp_trips WHERE id = %s",
        (trip_id,),
    )[0]
    assert stored["administration"] == TENANT
    assert stored["source"] == "device"
    assert stored["client_uuid"] == client_uuid

    audit = db.execute_query(
        "SELECT action, changed_by FROM zzp_trip_audit WHERE trip_id = %s", (trip_id,)
    )
    assert audit and audit[0]["action"] == "device_create"
    assert audit[0]["changed_by"].startswith("device:")

    # 3. replay: same payload, 200 duplicate, still exactly one row.
    replayed = client.post(
        "/api/public/zzp/trips", headers=headers, json=_payload(client_uuid)
    )
    assert replayed.status_code == 200
    assert replayed.get_json()["duplicate"] is True
    assert replayed.get_json()["data"]["trip_id"] == trip_id
    rows = db.execute_query(
        "SELECT COUNT(*) AS n FROM zzp_trips WHERE administration = %s AND client_uuid = %s",
        (TENANT, client_uuid),
    )
    assert rows[0]["n"] == 1

    # 4. the second entry starts where the first ended.
    again = client.get("/api/public/zzp/trips/context", headers=headers).get_json()[
        "data"
    ]
    assert again["last_end_odometer"] == 128037
    assert again["last_end_address"] == "Klant"

    # 5. revoke mid-shift: the token stops working immediately, and writes nothing.
    device_id = db.execute_query(
        "SELECT id FROM zzp_device_tokens WHERE administration = %s", (TENANT,)
    )[0]["id"]
    DeviceTokenService(db=db).revoke(TENANT, device_id, revoked_by="integration-test")

    blocked = client.post(
        "/api/public/zzp/trips", headers=headers, json=_payload(str(uuid.uuid4()))
    )
    assert blocked.status_code == 401
    assert blocked.get_json()["code"] == "DEVICE_TOKEN_INVALID"
    assert (
        client.get("/api/public/zzp/trips/context", headers=headers).status_code == 401
    )
    assert (
        db.execute_query(
            "SELECT COUNT(*) AS n FROM zzp_trips WHERE administration = %s", (TENANT,)
        )[0]["n"]
        == 1
    )
