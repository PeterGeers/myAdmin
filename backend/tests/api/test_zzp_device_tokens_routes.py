"""API tests for the ZZP device-token endpoints (B2 — device pairing).

Covers R2 (mint / replace), R3 (list, revoke), R5 (gates, no leaks).
Auth decorators and the service are mocked; a real Flask test client is used.

Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-intake/design.md §3, §6
"""

import importlib
import os
import sys
from functools import wraps
from unittest.mock import Mock, patch

import pytest
from flask import Flask

from domain_errors import ValidationError
from services.zzp_device_token_service import TOKEN_MARKER

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

TENANT = "TestTenant"
USER = "test@example.com"

# Fixture credential value. Assembled from the real marker at import time so this file holds no
# literal that a secret scanner could read as a minted token (GitGuardian false positive).
TOKEN_FIXTURE = f"{TOKEN_MARKER}fixture"


def _passthrough_cognito(required_permissions=None):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            kwargs["user_email"] = USER
            kwargs["user_roles"] = ["ZZP_CRUD"]
            return f(*args, **kwargs)

        return wrapper

    return decorator


def _passthrough_tenant():
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            kwargs["tenant"] = TENANT
            kwargs["user_tenants"] = [TENANT]
            return f(*args, **kwargs)

        return wrapper

    return decorator


def _passthrough_module(module_name):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            return f(*args, **kwargs)

        return wrapper

    return decorator


@pytest.fixture
def mock_service():
    return Mock()


@pytest.fixture
def client(mock_service):
    """Flask test client with mocked auth/module decorators and token service."""
    with (
        patch("auth.cognito_utils.cognito_required", side_effect=_passthrough_cognito),
        patch("auth.tenant_context.tenant_required", side_effect=_passthrough_tenant),
        patch(
            "services.module_registry.module_required", side_effect=_passthrough_module
        ),
        patch("database.DatabaseManager", return_value=Mock()),
        patch("shared_limiter.limiter", Mock(limit=lambda *a, **k: lambda f: f)),
    ):
        import routes.zzp_device_token_routes as routes_mod

        importlib.reload(routes_mod)
        routes_mod._get_service = lambda: mock_service
        app = Flask(__name__)
        app.config["TESTING"] = True
        app.register_blueprint(routes_mod.zzp_device_bp)
        yield app.test_client()


DEVICE_ROW = {
    "id": 12,
    "administration": TENANT,
    "vehicle_id": 3,
    "created_by": USER,
    "label": "Mijn telefoon",
    "token_prefix": TOKEN_FIXTURE,
    "expires_at": "2027-06-08 00:00:00",
    "created_at": "2026-12-10 20:00:00",
}


@pytest.mark.api
class TestMintDeviceToken:
    def test_returns_201_with_the_token_once(self, client, mock_service):
        mock_service.mint.return_value = {
            "token": TOKEN_FIXTURE,
            "device": DEVICE_ROW,
        }

        resp = client.post(
            "/api/zzp/device-tokens", json={"label": "Mijn telefoon", "vehicle_id": 3}
        )

        assert resp.status_code == 201
        data = resp.get_json()["data"]
        assert data["token"] == TOKEN_FIXTURE
        assert data["device_token_id"] == 12
        assert data["token_prefix"] == TOKEN_FIXTURE
        mock_service.mint.assert_called_once_with(
            tenant=TENANT, vehicle_id=3, label="Mijn telefoon", created_by=USER
        )

    def test_missing_vehicle_id_is_a_400(self, client, mock_service):
        resp = client.post("/api/zzp/device-tokens", json={"label": "Mijn telefoon"})
        assert resp.status_code == 400
        assert resp.get_json()["code"] == "VALIDATION_FAILED"
        mock_service.mint.assert_not_called()

    def test_service_validation_error_is_surfaced(self, client, mock_service):
        mock_service.mint.side_effect = ValidationError(
            "Device limit reached (5 devices)"
        )
        resp = client.post(
            "/api/zzp/device-tokens", json={"label": "x", "vehicle_id": 3}
        )
        assert resp.status_code in (400, 409)
        assert "limit" in resp.get_json()["error"].lower()


@pytest.mark.api
class TestListDeviceTokens:
    def test_lists_without_hash_or_token(self, client, mock_service):
        mock_service.list_devices.return_value = [
            {**DEVICE_ROW, "state": "active", "vehicle_label": "Bus"}
        ]

        resp = client.get("/api/zzp/device-tokens")

        assert resp.status_code == 200
        body = resp.get_json()["data"]
        assert len(body) == 1
        assert body[0]["state"] == "active"
        assert "token" not in body[0]
        assert "token_hash" not in body[0]
        mock_service.list_devices.assert_called_once_with(TENANT)


@pytest.mark.api
class TestRevokeDeviceToken:
    def test_revokes_and_reports_who(self, client, mock_service):
        mock_service.revoke.return_value = {
            "id": 12,
            "revoked_at": "2026-12-10 20:05:00",
            "revoked_by": USER,
        }

        resp = client.delete("/api/zzp/device-tokens/12")

        assert resp.status_code == 200
        assert resp.get_json()["data"]["revoked_by"] == USER
        mock_service.revoke.assert_called_once_with(TENANT, 12, revoked_by=USER)

    def test_idempotent_second_revoke_still_200(self, client, mock_service):
        mock_service.revoke.return_value = {
            "id": 12,
            "revoked_at": "2026-12-10 20:05:00",
            "revoked_by": USER,
        }
        assert client.delete("/api/zzp/device-tokens/12").status_code == 200
        assert client.delete("/api/zzp/device-tokens/12").status_code == 200

    def test_unknown_device_is_rejected(self, client, mock_service):
        mock_service.revoke.side_effect = ValidationError("Device 999 not found")
        resp = client.delete("/api/zzp/device-tokens/999")
        assert resp.status_code in (400, 404)
