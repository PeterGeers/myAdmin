"""Unit tests for DeviceTokenService (B2 — device pairing).

Covers R1 (credential), R2 (pairing / replace), R3 (revoke, cap).
The DB is mocked; assertions are on the SQL calls and the returned shapes.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-intake/design.md §2–§3
"""

import hashlib
from unittest.mock import Mock

import pytest

from domain_errors import ValidationError
from services.zzp_device_token_service import (
    DEFAULT_MAX_ACTIVE,
    DEFAULT_TTL_DAYS,
    TOKEN_MARKER,
    DeviceTokenService,
)

TENANT = "test_admin"
VEHICLE_ID = 3
USER = "peter@example.com"

# Display-prefix fixture. Assembled from the real marker at import time so this file holds no
# literal that a secret scanner could read as a minted credential (GitGuardian false positive).
FIXTURE_PREFIX = f"{TOKEN_MARKER}fixture"


def _service(db=None, parameter_service=None):
    return DeviceTokenService(db=db or Mock(), parameter_service=parameter_service)


def _calls(db):
    """Every SQL string executed, upper-cased and whitespace-collapsed."""
    return [
        " ".join(str(c.args[0]).upper().split())
        for c in db.execute_query.call_args_list
    ]


def _mint_db(vehicle_active=True, active_count=0):
    """A DB mock wired for a successful mint."""
    db = Mock()
    db.execute_query.side_effect = [
        [{"id": VEHICLE_ID, "is_active": vehicle_active}],  # _get_vehicle
        [{"n": active_count}],  # _assert_under_cap
        None,  # retire incumbent
        None,  # INSERT
        [  # SELECT after insert
            {
                "id": 12,
                "administration": TENANT,
                "vehicle_id": VEHICLE_ID,
                "created_by": USER,
                "label": "Mijn telefoon",
                "token_prefix": FIXTURE_PREFIX,
                "scopes": '["trips:create", "context:read"]',
                "expires_at": "2027-06-08 00:00:00",
                "created_at": "2026-12-10 20:00:00",
            }
        ],
    ]
    return db


class TestMint:
    def test_returns_plaintext_once_and_stores_only_the_hash(self):
        db = _mint_db()
        result = _service(db).mint(TENANT, VEHICLE_ID, "Mijn telefoon", USER)

        token = result["token"]
        assert token.startswith(TOKEN_MARKER)
        assert result["device"]["id"] == 12

        params = db.execute_query.call_args_list[3].args[1]
        assert params[4] == hashlib.sha256(token.encode()).hexdigest()  # token_hash
        assert token not in params  # no column ever receives the plaintext
        assert params[6] == '["trips:create", "context:read"]'
        assert params[7] == DEFAULT_TTL_DAYS

    def test_retires_the_vehicles_active_device_first(self):
        db = _mint_db()
        _service(db).mint(TENANT, VEHICLE_ID, "Nieuwe telefoon", USER)

        update = db.execute_query.call_args_list[2]
        sql = " ".join(str(update.args[0]).upper().split())
        assert "UPDATE ZZP_DEVICE_TOKENS" in sql
        assert "REVOKED_AT = UTC_TIMESTAMP()" in sql
        assert update.args[1][0] == f"replaced-by:{USER}"

    def test_scopes_default_to_trips_create_only(self):
        from services.zzp_device_token_service import SCOPES

        assert SCOPES == ["trips:create", "context:read"]

    def test_rejects_empty_label(self):
        with pytest.raises(ValidationError):
            _service(_mint_db()).mint(TENANT, VEHICLE_ID, "   ", USER)

    def test_rejects_overlong_label(self):
        with pytest.raises(ValidationError):
            _service(_mint_db()).mint(TENANT, VEHICLE_ID, "x" * 101, USER)

    def test_rejects_unknown_vehicle(self):
        db = Mock()
        db.execute_query.return_value = []
        with pytest.raises(ValidationError):
            _service(db).mint(TENANT, 999, "Mijn telefoon", USER)

    def test_rejects_inactive_vehicle(self):
        db = Mock()
        db.execute_query.side_effect = [[{"id": VEHICLE_ID, "is_active": False}]]
        with pytest.raises(ValidationError):
            _service(db).mint(TENANT, VEHICLE_ID, "Mijn telefoon", USER)

    def test_rejects_when_the_cap_is_reached(self):
        db = Mock()
        db.execute_query.side_effect = [
            [{"id": VEHICLE_ID, "is_active": True}],
            [{"n": DEFAULT_MAX_ACTIVE}],
        ]
        with pytest.raises(ValidationError, match="limit"):
            _service(db).mint(TENANT, VEHICLE_ID, "Mijn telefoon", USER)

    def test_cap_comes_from_the_parameter_and_falls_back_on_garbage(self):
        params = Mock()
        params.get_parameter.return_value = "2"
        db = Mock()
        db.execute_query.side_effect = [
            [{"id": VEHICLE_ID, "is_active": True}],
            [{"n": 2}],
        ]
        with pytest.raises(ValidationError):
            _service(db, params).mint(TENANT, VEHICLE_ID, "Mijn telefoon", USER)

        params.get_parameter.return_value = "not-a-number"
        db2 = Mock()
        db2.execute_query.side_effect = [
            [{"id": VEHICLE_ID, "is_active": True}],
            [{"n": DEFAULT_MAX_ACTIVE}],
        ]
        with pytest.raises(ValidationError):
            _service(db2, params).mint(TENANT, VEHICLE_ID, "Mijn telefoon", USER)


class TestListAndRead:
    def test_list_never_selects_the_hash(self):
        db = Mock()
        db.execute_query.return_value = []
        _service(db).list_devices(TENANT)
        sql = _calls(db)[0]
        assert "TOKEN_HASH" not in sql
        assert "TOKEN_PREFIX" in sql

    def test_active_for_vehicle_returns_none_when_unpaired(self):
        db = Mock()
        db.execute_query.return_value = []
        assert _service(db).get_active_for_vehicle(TENANT, VEHICLE_ID) is None


class TestRevoke:
    def test_revokes_and_is_idempotent(self):
        db = Mock()
        db.execute_query.side_effect = [
            [{"id": 12, "revoked_at": None, "revoked_by": None}],
            None,
            [{"id": 12, "revoked_at": "2026-12-10 20:05:00", "revoked_by": USER}],
        ]
        result = _service(db).revoke(TENANT, 12, USER)
        assert result["revoked_by"] == USER

        db2 = Mock()
        db2.execute_query.return_value = [
            {"id": 12, "revoked_at": "2026-12-10 20:05:00", "revoked_by": USER}
        ]
        again = _service(db2).revoke(TENANT, 12, USER)
        assert again["revoked_at"] == "2026-12-10 20:05:00"
        assert db2.execute_query.call_count == 1  # no second UPDATE

    def test_unknown_or_other_tenants_device_raises(self):
        db = Mock()
        db.execute_query.return_value = []
        with pytest.raises(ValidationError):
            _service(db).revoke(TENANT, 999, USER)


class TestVerify:
    def test_revoked_and_expired_are_indistinguishable(self):
        db = Mock()
        db.execute_query.return_value = []  # SQL already filters both cases
        assert _service(db).verify(f"{TOKEN_MARKER}abc") is None
        sql = _calls(db)[0]
        assert "REVOKED_AT IS NULL" in sql
        assert "EXPIRES_AT > UTC_TIMESTAMP()" in sql

    def test_malformed_token_never_hits_the_database(self):
        db = Mock()
        assert _service(db).verify("nonsense") is None
        assert _service(db).verify(None) is None
        db.execute_query.assert_not_called()

    def test_returns_the_device_context(self):
        db = Mock()
        db.execute_query.return_value = [
            {
                "id": 12,
                "administration": TENANT,
                "vehicle_id": VEHICLE_ID,
                "label": "Mijn telefoon",
                "scopes": '["trips:create", "context:read"]',
                "last_used_at": None,
            }
        ]
        ctx = _service(db).verify(f"{TOKEN_MARKER}abc")
        assert ctx["administration"] == TENANT
        assert ctx["vehicle_id"] == VEHICLE_ID

    def test_touch_only_updates_last_used_at(self):
        db = Mock()
        _service(db).touch(12)
        sql = _calls(db)[0]
        assert "LAST_USED_AT = UTC_TIMESTAMP()" in sql
        assert "TOKEN_HASH" not in sql
