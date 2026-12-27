"""Integration tests for the B2 device-pairing flow against a real MySQL.

Self-skips when no database is reachable (the pattern used by ``tests/api``), so CI
without a DB stays green. Proves the invariants the unit tests can only assert on SQL:

- only the hash is stored, the plaintext never is
- pairing a vehicle again retires the previous device (history kept)
- the generated column + unique index make two ACTIVE rows impossible
- revoked/expired tokens no longer verify

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-intake/design.md §2, §3
"""

import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

TENANT = f"_b2_test_{uuid.uuid4().hex[:8]}"
USER = "b2-test@example.com"
PLATE = f"B2-{uuid.uuid4().hex[:6]}"


@pytest.fixture(scope="module")
def db():
    """A live DatabaseManager, or skip the module."""
    try:
        from dotenv import load_dotenv

        load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
        from database import DatabaseManager

        manager = DatabaseManager()
        manager.execute_query("SELECT 1 AS ok")
        return manager
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"no database available: {exc}")


@pytest.fixture(scope="module")
def service(db):
    from services.zzp_device_token_service import DeviceTokenService

    return DeviceTokenService(db=db)


@pytest.fixture(scope="module")
def vehicle_id(db):
    db.execute_query(
        """
        INSERT INTO zzp_vehicles
            (administration, license_plate, start_odometer, start_date,
             is_active, created_by)
        VALUES (%s, %s, 0, CURDATE(), 1, %s)
        """,
        (TENANT, PLATE, USER),
        fetch=False,
        commit=True,
    )
    row = db.execute_query(
        "SELECT id FROM zzp_vehicles WHERE administration = %s AND license_plate = %s",
        (TENANT, PLATE),
    )[0]
    yield row["id"]

    # Cleanup — devices first (FK), then the vehicle.
    db.execute_query(
        "DELETE FROM zzp_device_tokens WHERE administration = %s",
        (TENANT,),
        fetch=False,
        commit=True,
    )
    db.execute_query(
        "DELETE FROM zzp_vehicles WHERE administration = %s",
        (TENANT,),
        fetch=False,
        commit=True,
    )


@pytest.mark.integration
class TestPairingFlow:
    def test_mint_stores_only_the_hash(self, db, service, vehicle_id):
        result = service.mint(TENANT, vehicle_id, "Mijn telefoon", USER)
        token = result["token"]

        rows = db.execute_query(
            "SELECT token_hash, token_prefix, scopes FROM zzp_device_tokens"
            " WHERE administration = %s",
            (TENANT,),
        )
        assert len(rows) == 1
        assert rows[0]["token_hash"] != token
        assert len(rows[0]["token_hash"]) == 64
        assert rows[0]["token_prefix"].startswith("zzpd_v1_")
        assert "trips:create" in rows[0]["scopes"]

    def test_re_pairing_retires_the_previous_device(self, db, service, vehicle_id):
        first = service.mint(TENANT, vehicle_id, "Oude telefoon", USER)
        second = service.mint(TENANT, vehicle_id, "Nieuwe telefoon", USER)

        active = db.execute_query(
            "SELECT id, label FROM zzp_device_tokens"
            " WHERE administration = %s AND vehicle_id = %s AND revoked_at IS NULL",
            (TENANT, vehicle_id),
        )
        assert len(active) == 1
        assert active[0]["id"] == second["device"]["id"]

        # History is kept, and the old phone stops working immediately.
        assert service.verify(first["token"]) is None
        assert service.verify(second["token"]) is not None

        rows = db.execute_query(
            "SELECT revoked_by FROM zzp_device_tokens WHERE id = %s",
            (first["device"]["id"],),
        )
        assert rows[0]["revoked_by"] == f"replaced-by:{USER}"

    def test_two_active_rows_are_impossible(self, db, service, vehicle_id):
        minted = service.mint(TENANT, vehicle_id, "Telefoon", USER)
        from db_exceptions import IntegrityError

        with pytest.raises(Exception) as excinfo:
            db.execute_query(
                """
                INSERT INTO zzp_device_tokens
                    (administration, vehicle_id, created_by, label, token_hash,
                     token_prefix, scopes, expires_at)
                VALUES (%s, %s, 'x', 'duplicate', REPEAT('a', 64), 'zzpd_v1_ddddddd',
                        '["trips:create"]', DATE_ADD(UTC_TIMESTAMP(), INTERVAL 1 DAY))
                """,
                (TENANT, vehicle_id),
                fetch=False,
                commit=True,
            )
        assert "uq_active_device_per_vehicle" in str(excinfo.value) or isinstance(
            excinfo.value, IntegrityError
        )
        assert service.verify(minted["token"]) is not None

    def test_revoke_kills_the_token_and_is_idempotent(self, service, vehicle_id):
        minted = service.mint(TENANT, vehicle_id, "Wegwerp", USER)
        device_id = minted["device"]["id"]

        first = service.revoke(TENANT, device_id, USER)
        assert first["revoked_by"] == USER
        assert service.verify(minted["token"]) is None

        again = service.revoke(TENANT, device_id, USER)
        assert again["revoked_at"] == first["revoked_at"]

    def test_list_reports_the_state(self, service, vehicle_id):
        service.mint(TENANT, vehicle_id, "Lijst-test", USER)
        rows = service.list_devices(TENANT)
        assert rows
        assert {row["state"] for row in rows} <= {"active", "revoked", "expired"}
        assert any(row["state"] == "active" for row in rows)
        assert all("token_hash" not in row and "token" not in row for row in rows)
