"""
API tests for routes/system_health_routes.py

Tests health/monitoring endpoints including public endpoints
and authentication enforcement on protected endpoints.

Requirements: 6.1, 6.2, 8.3
Reference: .kiro/specs/missing-py-tests/design.md
"""

import json
import os
from unittest.mock import MagicMock, patch

from environment.app_env import AppEnv
from environment.bootstrap import RESOLVED_ENV_CONFIG_KEY
from environment.environment_definition import ENVIRONMENT_DEFINITION
from environment.resolver import resolve

# ============================================================================
# Public Endpoint Tests
# ============================================================================


class TestPublicEndpoints:
    """Verify public endpoints respond without authentication."""

    def test_status_responds_without_auth(self, client):
        """GET /api/status is public and returns resolver-derived status info."""
        with patch.dict("os.environ", {"APP_ENV": "production"}, clear=False):
            response = client.get("/api/status")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "ok"
        assert data["mode"] == "PRODUCTION"
        assert data["environment"] == "production"
        assert data["database"] == "finance"
        # The retired legacy switch must never resurface in the payload.
        assert "TEST_MODE" not in data
        assert "legacy_schema" not in json.dumps(data)

    def test_health_responds_without_auth(self, client):
        """GET /api/health is public and returns health info."""
        response = client.get("/api/health")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "healthy"
        assert "scalability" in data

    def test_db_config_unauthenticated_returns_401_or_403(self, client):
        """GET /api/db-config is SysAdmin-only (S2 T6, R1.1).

        This endpoint leaks DB host/user/database + env-var presence, so it is
        no longer public — an unauthenticated request must be rejected.
        """
        response = client.get("/api/db-config")
        assert response.status_code in (401, 403)

    def test_db_config_sysadmin_returns_200(self, client, mock_auth_sysadmin):
        """SysAdmin can still read /api/db-config for diagnostics."""
        with patch.dict(
            "os.environ",
            {
                "APP_ENV": "test",
                "DB_HOST": "localhost",
                "DB_PORT": "3306",
                "DB_USER": "testuser",
                "DB_NAME": "testdb",
            },
            clear=False,
        ):
            response = client.get("/api/db-config", headers=mock_auth_sysadmin)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["app_env"] == "test"
        assert data["mysql_target_label"] == "TEST"
        assert data["mysql_schema"] == "finance"
        assert data["computed_database"] == "finance"
        assert "DB_HOST" in data
        assert "computed_host" in data
        # The retired legacy switch must never resurface in the payload.
        assert "TEST_MODE" not in data
        assert "legacy_schema" not in json.dumps(data)

    def test_db_config_uses_bootstrapped_resolved_target(
        self, client, app, mock_auth_sysadmin
    ):
        """db-config reports the stored resolved target (Req 6.5 non-drift)."""
        resolved = resolve(AppEnv.PRODUCTION, ENVIRONMENT_DEFINITION)
        app.config[RESOLVED_ENV_CONFIG_KEY] = resolved
        try:
            with patch.dict("os.environ", {"APP_ENV": "test"}, clear=False):
                response = client.get("/api/db-config", headers=mock_auth_sysadmin)
        finally:
            app.config.pop(RESOLVED_ENV_CONFIG_KEY, None)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["app_env"] == "production"
        assert data["mysql_target_label"] == "PRODUCTION"
        assert data["computed_database"] == "finance"


# ============================================================================
# Status Endpoint Tests
# ============================================================================


class TestStatusEndpoint:
    """Tests for GET /api/status (resolver-derived target)."""

    def test_status_production_env_reports_production_target(self, client):
        """APP_ENV=production reports the PRODUCTION target with schema finance."""
        with patch.dict("os.environ", {"APP_ENV": "production"}, clear=False):
            response = client.get("/api/status")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["mode"] == "PRODUCTION"
        assert data["environment"] == "production"
        assert data["database"] == "finance"

    def test_status_test_env_reports_test_target_and_never_legacy_schema(self, client):
        """APP_ENV=test reports the TEST target, schema finance (no legacy_schema)."""
        with patch.dict("os.environ", {"APP_ENV": "test"}, clear=False):
            response = client.get("/api/status")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["mode"] == "TEST"
        assert data["environment"] == "test"
        # The schema is always `finance`; the retired `legacy_schema` name and the
        # legacy TEST_MODE field must never be emitted.
        assert data["database"] == "finance"
        assert "TEST_MODE" not in data
        assert "legacy_schema" not in json.dumps(data)

    def test_status_bootstrapped_resolved_config_wins(self, client, app):
        """A bootstrapped RESOLVED_ENV wins over APP_ENV (Req 6.5 non-drift)."""
        resolved = resolve(AppEnv.PRODUCTION, ENVIRONMENT_DEFINITION)
        app.config[RESOLVED_ENV_CONFIG_KEY] = resolved
        try:
            with patch.dict("os.environ", {"APP_ENV": "test"}, clear=False):
                response = client.get("/api/status")
        finally:
            app.config.pop(RESOLVED_ENV_CONFIG_KEY, None)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["mode"] == "PRODUCTION"
        assert data["environment"] == "production"

    def test_status_unresolved_app_env_returns_503(self, client, app):
        """No stored config and no APP_ENV returns a stable 503 label (Req 1.3)."""
        app.config.pop(RESOLVED_ENV_CONFIG_KEY, None)
        with patch.dict("os.environ", {}, clear=False):
            os.environ.pop("APP_ENV", None)
            response = client.get("/api/status")

        assert response.status_code == 503
        data = json.loads(response.data)
        assert data["status"] == "error"
        assert data["error"] == "environment_unresolved"
        # No exception text is exposed to the public endpoint.
        assert "detail" not in data


# ============================================================================
# Health Endpoint Tests
# ============================================================================


class TestHealthEndpoint:
    """Tests for GET /api/health."""

    def test_health_without_scalability_manager(self, client):
        """Health returns baseline info when scalability manager is None."""
        with patch(
            "routes.system_health_routes.scalability_manager_ref", return_value=None
        ):
            response = client.get("/api/health")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "healthy"
        assert data["scalability"]["manager_active"] is False
        assert data["scalability"]["concurrent_user_capacity"] == "1x baseline"

    def test_health_with_scalability_manager(self, client):
        """Health returns enhanced info when scalability manager is active."""
        mock_manager = MagicMock()
        mock_manager.get_health_status.return_value = {
            "health_score": 95,
            "status": "healthy",
            "scalability_ready": True,
        }

        with patch(
            "routes.system_health_routes.scalability_manager_ref",
            return_value=mock_manager,
        ):
            response = client.get("/api/health")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "healthy"
        assert data["scalability"]["manager_active"] is True
        assert data["scalability"]["concurrent_user_capacity"] == "10x baseline"
        assert data["scalability"]["health_score"] == 95


# ============================================================================
# Authentication Enforcement Tests (Protected Endpoints)
# ============================================================================


class TestProtectedEndpointsAuth:
    """Verify auth enforcement on protected endpoints."""

    def test_api_test_unauthenticated_returns_401_or_403(self, client):
        """Unauthenticated request to /api/test should be rejected."""
        auth_error = {
            "statusCode": 401,
            "body": '{"error": "Unauthorized", "message": "Missing or invalid token"}',
        }
        with patch(
            "auth.cognito_utils.extract_user_credentials",
            return_value=(None, None, auth_error),
        ):
            response = client.get("/api/test")
        assert response.status_code in (401, 403)

    def test_str_test_unauthenticated_returns_401_or_403(self, client):
        """Unauthenticated request to /api/str/test should be rejected."""
        auth_error = {
            "statusCode": 401,
            "body": '{"error": "Unauthorized", "message": "Missing or invalid token"}',
        }
        with patch(
            "auth.cognito_utils.extract_user_credentials",
            return_value=(None, None, auth_error),
        ):
            response = client.get("/api/str/test")
        assert response.status_code in (401, 403)

    def test_google_drive_token_health_unauthenticated_returns_401_or_403(self, client):
        """Unauthenticated request to token-health should be rejected."""
        auth_error = {
            "statusCode": 401,
            "body": '{"error": "Unauthorized", "message": "Missing or invalid token"}',
        }
        with patch(
            "auth.cognito_utils.extract_user_credentials",
            return_value=(None, None, auth_error),
        ):
            response = client.get("/api/google-drive/token-health")
        assert response.status_code in (401, 403)

    def test_api_test_authenticated_returns_200(self, client, mock_auth):
        """Authenticated request to /api/test returns 200."""
        response = client.get("/api/test", headers=mock_auth)
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "Server is working"

    def test_str_test_authenticated_returns_200(self, client, mock_auth):
        """Authenticated request to /api/str/test returns 200."""
        response = client.get("/api/str/test", headers=mock_auth)
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "STR endpoints working"

    @patch("database.DatabaseManager")
    @patch("services.credential_service.CredentialService")
    def test_google_drive_token_health_sysadmin_returns_200(
        self, mock_cred_service_class, mock_db_class, client, mock_auth_sysadmin
    ):
        """SysAdmin can access token-health endpoint."""
        mock_db = MagicMock()
        mock_db_class.return_value = mock_db
        mock_cred_service = MagicMock()
        mock_cred_service_class.return_value = mock_cred_service
        mock_cred_service.get_credential.return_value = {
            "expiry": "2025-12-31T00:00:00Z"
        }

        response = client.get(
            "/api/google-drive/token-health", headers=mock_auth_sysadmin
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "overall_status" in data
        assert "tenants" in data


# ============================================================================
# Dynamic Tenant Query Tests (Task 7.3 verification)
# ============================================================================


class TestTokenHealthDynamicTenants:
    """Verify the token-health endpoint uses dynamic tenant query from DB."""

    @patch("services.credential_service.CredentialService")
    @patch("routes.system_health_routes.DatabaseManager")
    def test_token_health_queries_db_for_tenants(
        self, mock_db_class, mock_cred_service_class, client, mock_auth_sysadmin
    ):
        """Token-health calls DB query to get distinct tenants."""
        mock_db = MagicMock()
        mock_db_class.return_value = mock_db
        mock_db.execute_query.return_value = [
            {"administration": "GoodwinSolutions"},
            {"administration": "PeterPrive"},
        ]
        mock_cred_service = MagicMock()
        mock_cred_service_class.return_value = mock_cred_service
        mock_cred_service.get_credential.return_value = {
            "expiry": "2026-12-31T00:00:00Z"
        }

        response = client.get(
            "/api/google-drive/token-health", headers=mock_auth_sysadmin
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        # Verify results returned for each tenant from DB
        assert "GoodwinSolutions" in data["tenants"]
        assert "PeterPrive" in data["tenants"]
        # Verify the DB was queried for tenants
        mock_db.execute_query.assert_called_once_with(
            "SELECT DISTINCT administration FROM rekeningschema WHERE administration IS NOT NULL"
        )

    @patch("services.credential_service.CredentialService")
    @patch("routes.system_health_routes.DatabaseManager")
    def test_token_health_handles_empty_tenant_list(
        self, mock_db_class, mock_cred_service_class, client, mock_auth_sysadmin
    ):
        """Token-health handles gracefully when no tenants in DB."""
        mock_db = MagicMock()
        mock_db_class.return_value = mock_db
        mock_db.execute_query.return_value = []
        mock_cred_service = MagicMock()
        mock_cred_service_class.return_value = mock_cred_service

        response = client.get(
            "/api/google-drive/token-health", headers=mock_auth_sysadmin
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["tenants"] == {}
        assert data["overall_status"] == "healthy"

    @patch("services.credential_service.CredentialService")
    @patch("routes.system_health_routes.DatabaseManager")
    def test_token_health_returns_results_for_all_tenants(
        self, mock_db_class, mock_cred_service_class, client, mock_auth_sysadmin
    ):
        """Token-health iterates over all tenants from dynamic query."""
        mock_db = MagicMock()
        mock_db_class.return_value = mock_db
        mock_db.execute_query.return_value = [
            {"administration": "TenantA"},
            {"administration": "TenantB"},
            {"administration": "TenantC"},
        ]
        mock_cred_service = MagicMock()
        mock_cred_service_class.return_value = mock_cred_service
        mock_cred_service.get_credential.return_value = {
            "expiry": "2026-06-15T00:00:00Z"
        }

        response = client.get(
            "/api/google-drive/token-health", headers=mock_auth_sysadmin
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        # All three tenants should have results
        assert len(data["tenants"]) == 3
        assert "TenantA" in data["tenants"]
        assert "TenantB" in data["tenants"]
        assert "TenantC" in data["tenants"]
        # Credential service called once per tenant
        assert mock_cred_service.get_credential.call_count == 3


# ============================================================================
# DB Diagnostics Tests (db-test happy path + error-envelope)
#
# Task 9 (code-quality-fixes-2026-10-28): the SysAdmin-only diagnostics endpoints
# route their caught-exception paths through routes.error_responses
# (error_response / error_payload). These tests pin the happy path and the
# caller-safe envelope — a generic message + correlation error_id, with the raw
# exception text NOT leaked (CodeQL py/stack-trace-exposure, steering rule 30).
# ============================================================================


class TestDbTestEndpoint:
    """Tests for GET /api/db-test (SysAdmin-only diagnostics)."""

    def test_db_test_unauthenticated_returns_401_or_403(self, client):
        """db-test leaks connection details, so it is SysAdmin-only (S2 T6)."""
        auth_error = {
            "statusCode": 401,
            "body": '{"error": "Unauthorized", "message": "Missing or invalid token"}',
        }
        with patch(
            "auth.cognito_utils.extract_user_credentials",
            return_value=(None, None, auth_error),
        ):
            response = client.get("/api/db-test")
        assert response.status_code in (401, 403)

    def test_db_test_non_sysadmin_returns_403(self, client, mock_auth):
        """A non-SysAdmin caller (TenantAdmin) is rejected with 403."""
        response = client.get("/api/db-test", headers=mock_auth)
        assert response.status_code == 403

    @patch("routes.system_health_routes.DatabaseManager")
    def test_db_test_success_returns_connection_info(
        self, mock_db_class, client, mock_auth_sysadmin
    ):
        """A SysAdmin gets a successful connectivity probe with config details."""
        mock_db = MagicMock()
        mock_db_class.return_value = mock_db
        mock_db.execute_query.return_value = [{"test": 1}]
        mock_db.config = {
            "host": "localhost",
            "port": 3306,
            "user": "testuser",
            "database": "finance",
        }

        response = client.get("/api/db-test", headers=mock_auth_sysadmin)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "success"
        assert data["config"]["database"] == "finance"
        assert data["test_query_result"] == [{"test": 1}]

    @patch("routes.system_health_routes.DatabaseManager")
    def test_db_test_failure_uses_error_envelope(
        self, mock_db_class, client, mock_auth_sysadmin
    ):
        """A connection failure returns the generic error_payload envelope.

        The body carries a generic message + correlation ``error_id`` and the raw
        exception text (which could expose host/credentials) does NOT leak.
        """
        mock_db = MagicMock()
        mock_db_class.return_value = mock_db
        mock_db.execute_query.side_effect = Exception("secret-host:3306 access denied")

        response = client.get("/api/db-test", headers=mock_auth_sysadmin)

        assert response.status_code == 500
        data = json.loads(response.data)
        assert data["status"] == "error"
        assert "secret-host" not in json.dumps(data)
        assert "error_id" in data


class TestTokenHealthErrorEnvelope:
    """The token-health top-level failure returns the error_payload envelope."""

    @patch("routes.system_health_routes.DatabaseManager")
    def test_token_health_db_failure_uses_error_envelope(
        self, mock_db_class, client, mock_auth_sysadmin
    ):
        """A failure resolving tenants degrades to an error envelope (no leak)."""
        mock_db = MagicMock()
        mock_db_class.return_value = mock_db
        mock_db.execute_query.side_effect = Exception("secret-schema-detail")

        response = client.get(
            "/api/google-drive/token-health", headers=mock_auth_sysadmin
        )

        assert response.status_code == 500
        data = json.loads(response.data)
        assert data["overall_status"] == "error"
        assert "secret-schema-detail" not in json.dumps(data)
        assert "error_id" in data
