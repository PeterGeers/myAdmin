import json
import os
import sys
from unittest.mock import Mock, patch

import pytest

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "src"))

pytestmark = [pytest.mark.api]

# Import the blueprints with their REAL auth decorators and authenticate requests via the
# fixture below. The previous design patched `cognito_required` / `tenant_required` at
# IMPORT time, which only worked if THIS module happened to be the first to import the
# shared blueprints — once another suite imported them (Python caches modules) the
# already-wrapped views enforced auth and every request 401'd. A fixture is order-
# independent and, unlike a module reload, does not mutate the shared module for other
# suites (task 22: `tests/api` must be self-isolating).
from flask import Flask

from reporting_routes import ReportingService, reporting_bp
from routes.financial_reporting_routes import financial_reporting_bp


@pytest.fixture(autouse=True)
def _authenticated_caller():
    """Authenticate every request here as a GoodwinSolutions ``Finance_CRUD`` caller.

    Mirrors what the old import-time decorator mocks injected (email / roles / tenant /
    user_tenants), but through the REAL decorators so the module can be imported in any
    order. ``auth.role_cache.get_tenant_roles`` stays pinned by the directory conftest.
    """
    with (
        patch(
            "auth.cognito_utils.extract_user_credentials",
            return_value=("test@example.com", ["Finance_CRUD"], None),
        ),
        patch("auth.tenant_context.get_current_tenant", return_value="GoodwinSolutions"),
        patch(
            "auth.tenant_context.get_user_tenants",
            return_value=["GoodwinSolutions", "PeterPrive"],
        ),
    ):
        yield


class TestReportingService:
    @patch("reporting_routes.DatabaseManager")
    def test_init_uses_fixed_mutaties_table(self, mock_db):
        # `test_mode` is removed from ReportingService. The schema
        # is always `finance` (environment selected by APP_ENV), so the table name
        # is fixed to `mutaties` — there is no `mutaties_test` switch anymore.
        service = ReportingService()

        assert service.table_name == "mutaties"
        mock_db.assert_called_once_with()

    @patch("reporting_routes.DatabaseManager")
    def test_get_cursor_context_manager(self, mock_db):
        mock_cursor = Mock()
        # The service reads through `self.db.get_cursor_only()` - the connection-free READ
        # accessor (steering 31) - which yields ONLY the cursor, so there is no `conn` to mock.
        mock_db.return_value.get_cursor_only.return_value.__enter__ = Mock(
            return_value=mock_cursor
        )
        mock_db.return_value.get_cursor_only.return_value.__exit__ = Mock(return_value=False)

        service = ReportingService()

        with service.get_cursor() as cursor:
            assert cursor == mock_cursor

        # Lifecycle (close) is owned by the manager's get_cursor_only context manager, and the
        # write-capable accessor must NOT be used on this read path.
        mock_db.return_value.get_cursor_only.return_value.__enter__.assert_called_once()
        mock_db.return_value.get_cursor_only.return_value.__exit__.assert_called_once()
        mock_db.return_value.get_cursor.assert_not_called()

    def test_build_where_clause_empty_conditions(self):
        service = ReportingService()

        where_clause, params = service.build_where_clause({})

        assert where_clause == "1=1"
        assert params == []

    def test_build_where_clause_date_range(self):
        service = ReportingService()
        conditions = {"date_range": {"from": "2023-01-01", "to": "2023-12-31"}}

        where_clause, params = service.build_where_clause(conditions)

        assert "TransactionDate BETWEEN %s AND %s" in where_clause
        assert params == ["2023-01-01", "2023-12-31"]

    def test_build_where_clause_years(self):
        service = ReportingService()
        conditions = {"years": [2022, 2023]}

        where_clause, params = service.build_where_clause(conditions)

        assert "jaar IN (%s,%s)" in where_clause
        assert params == [2022, 2023]

    def test_build_where_clause_administration(self):
        service = ReportingService()
        conditions = {"administration": "Test"}

        where_clause, params = service.build_where_clause(conditions)

        assert "administration = %s" in where_clause
        assert params == ["Test"]

    def test_build_where_clause_skip_all_values(self):
        service = ReportingService()
        conditions = {"administration": "all", "profit_loss": "", "channel": None}

        where_clause, params = service.build_where_clause(conditions)

        assert where_clause == "1=1"
        assert params == []

    @patch("reporting_routes.DatabaseManager")
    def test_get_str_revenue_summary_success(self, mock_db):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [
            {
                "channel": "Airbnb",
                "listing": "Property1",
                "bookings": 10,
                "gross_revenue": 5000.0,
            }
        ]
        # Read now goes through self.db.get_cursor_only() -> cursor (no conn).
        mock_db.return_value.get_cursor_only.return_value.__enter__ = Mock(
            return_value=mock_cursor
        )
        mock_db.return_value.get_cursor_only.return_value.__exit__ = Mock(return_value=False)

        service = ReportingService()
        result = service.get_str_revenue_summary("2023-01-01", "2023-12-31")

        assert result["success"] is True
        assert len(result["data"]) == 1
        assert result["data"][0]["channel"] == "Airbnb"
        mock_cursor.execute.assert_called_once()

    @patch("reporting_routes.DatabaseManager")
    def test_get_str_revenue_summary_error(self, mock_db):
        mock_db.return_value.get_cursor_only.side_effect = Exception("Database error")

        service = ReportingService()
        result = service.get_str_revenue_summary("2023-01-01", "2023-12-31")

        assert result["success"] is False
        # Internal exception text must not leak (py/stack-trace-exposure): the
        # caller gets a generic message plus a correlation error_id; the full
        # exception is logged server-side keyed by that id.
        assert result["error"] == "Report generation failed"
        assert "Database error" not in result["error"]
        assert "error_id" in result


class TestReportingRoutes:
    @pytest.fixture
    def app(self):
        app = Flask(__name__)
        app.register_blueprint(reporting_bp, url_prefix="/api/reporting")
        # The reporting surface is split across TWO blueprints now: `/balance-data`,
        # `/trends-data` and `/reference-analysis` live in `financial_reporting_bp`
        # (src/routes/financial_reporting_routes.py). Register both on the same prefix,
        # exactly as src/app.py does (url_prefix="/api/reports" there).
        app.register_blueprint(financial_reporting_bp, url_prefix="/api/reporting")
        app.config["TESTING"] = True
        return app

    @pytest.fixture
    def client(self, app):
        c = app.test_client()
        # Send a Bearer token on every request so @tenant_required reads the caller's
        # tenants (patched by `_authenticated_caller`) instead of 403-ing on a missing
        # Authorization header.
        c.environ_base = {**(c.environ_base or {}), "HTTP_AUTHORIZATION": "Bearer test-token"}
        return c

    @patch("reporting_routes.ReportingService")
    def test_get_str_revenue_success(self, mock_service, client):
        mock_service.return_value.get_str_revenue_summary.return_value = {
            "success": True,
            "data": [{"channel": "Airbnb", "bookings": 5}],
        }

        response = client.get("/api/reporting/str-revenue")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(data["data"]) == 1

    @patch("reporting_routes.ReportingService")
    def test_get_account_summary_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [{"account": "1000", "debet_total": 500}]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )

        response = client.get("/api/reporting/account-summary")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(data["data"]) == 1

    @patch("reporting_routes.ReportingService")
    def test_get_mutaties_table_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [
            {
                "TransactionDate": "2023-01-01",
                "Amount": 100,
                "Administration": "GoodwinSolutions",
            }
        ]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )
        mock_service.return_value.build_where_clause.return_value = (
            "administration = %s",
            ["GoodwinSolutions"],
        )

        response = client.get(
            "/api/reporting/mutaties-table?administration=GoodwinSolutions"
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(data["data"]) == 1

    # These three endpoints moved to `routes/financial_reporting_routes.py`, whose handlers
    # build a `FinancialReportingService` - patching the OLD `reporting_routes.ReportingService`
    # symbol left the real service (and a real DatabaseManager) running, which is what turned
    # these into 500s once the blueprint was registered again.
    @patch("routes.financial_reporting_routes.FinancialReportingService")
    def test_get_balance_data_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [
            {"Parent": "Assets", "ledger": "1000", "total_amount": 1000}
        ]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )
        mock_service.return_value.build_where_clause.return_value = ("1=1", [])

        response = client.get("/api/reporting/balance-data")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(data["data"]) == 1

    # These three endpoints moved to `routes/financial_reporting_routes.py`, whose handlers
    # build a `FinancialReportingService` - patching the OLD `reporting_routes.ReportingService`
    # symbol left the real service (and a real DatabaseManager) running, which is what turned
    # these into 500s once the blueprint was registered again.
    @patch("routes.financial_reporting_routes.FinancialReportingService")
    def test_get_trends_data_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [
            {"Parent": "Revenue", "year": 2023, "total_amount": 5000}
        ]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )
        mock_service.return_value.build_where_clause.return_value = ("1=1", [])

        response = client.get("/api/reporting/trends-data?years=2023")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(data["data"]) == 1

    @patch("reporting_routes.ReportingService")
    def test_get_filter_options_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.side_effect = [
            [{"administration": "GoodwinSolutions"}, {"administration": "PeterPrive"}],
            [{"Reknum": "1000"}, {"Reknum": "2000"}],
            [{"ReferenceNumber": "REF001"}],
        ]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )

        response = client.get("/api/reporting/filter-options")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert data["administrations"] == ["GoodwinSolutions", "PeterPrive"]
        assert data["ledgers"] == ["1000", "2000"]
        assert data["references"] == ["REF001"]

    @patch("reporting_routes.ReportingService")
    def test_get_available_years_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [{"value": 2023}, {"value": 2022}]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )

        response = client.get("/api/reporting/available-years")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert data["years"] == ["2023", "2022"]

        # Verify tenant filtering was applied
        mock_cursor.execute.assert_called_once()
        call_args = mock_cursor.execute.call_args
        query = call_args[0][0]
        params = call_args[0][1]
        assert "administration IN" in query
        assert params == ["GoodwinSolutions", "PeterPrive"]

    @patch("reporting_routes.ReportingService")
    def test_get_available_data_years_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [{"value": 2023}, {"value": 2022}]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )

        response = client.get("/api/reporting/available-years")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert data["years"] == ["2023", "2022"]

        # Verify tenant filtering was applied
        mock_cursor.execute.assert_called_once()
        call_args = mock_cursor.execute.call_args
        query = call_args[0][0]
        params = call_args[0][1]
        assert "administration IN" in query
        assert params == ["GoodwinSolutions", "PeterPrive"]

    @patch("reporting_routes.ReportingService")
    def test_get_available_data_references_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.return_value = [{"value": "REF001"}, {"value": "REF002"}]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )

        response = client.get("/api/reporting/available-references")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert data["references"] == ["REF001", "REF002"]

        # Verify tenant filtering was applied
        mock_cursor.execute.assert_called_once()
        call_args = mock_cursor.execute.call_args
        query = call_args[0][0]
        params = call_args[0][1]
        assert "administration IN" in query
        assert params == ["GoodwinSolutions", "PeterPrive"]

    def test_get_available_data_invalid_type(self, client):
        response = client.get("/api/reporting/available-invalid")

        assert response.status_code == 400
        data = json.loads(response.data)
        assert data["success"] is False
        assert data["error"] == "Invalid data type"

    @patch("reporting_routes.DatabaseManager")
    def test_get_check_reference_success(self, mock_db, client):
        # Mock database execute_query to return summary and transactions
        mock_db_instance = Mock()
        mock_db.return_value = mock_db_instance

        # Mock summary query result
        summary_data = [
            {"ReferenceNumber": "REF001", "transaction_count": 2, "total_amount": 100.0}
        ]

        # Mock transactions query result
        transactions_data = [
            {
                "TransactionDate": "2023-01-01",
                "TransactionNumber": "TRX001",
                "TransactionDescription": "Test transaction 1",
                "Amount": 50.0,
                "Reknum": "1000",
                "AccountName": "Cash",
                "Administration": "GoodwinSolutions",
            },
            {
                "TransactionDate": "2023-01-02",
                "TransactionNumber": "TRX002",
                "TransactionDescription": "Test transaction 2",
                "Amount": 50.0,
                "Reknum": "1000",
                "AccountName": "Cash",
                "Administration": "GoodwinSolutions",
            },
        ]

        # Setup execute_query to return different results for different queries
        mock_db_instance.execute_query.side_effect = [summary_data, transactions_data]

        response = client.get(
            "/api/reporting/check-reference?referenceNumber=REF001&administration=GoodwinSolutions"
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(data["summary"]) == 1
        assert data["summary"][0]["ReferenceNumber"] == "REF001"
        assert data["summary"][0]["transaction_count"] == 2
        assert data["summary"][0]["total_amount"] == 100.0
        assert len(data["transactions"]) == 2

    # These three endpoints moved to `routes/financial_reporting_routes.py`, whose handlers
    # build a `FinancialReportingService` - patching the OLD `reporting_routes.ReportingService`
    # symbol left the real service (and a real DatabaseManager) running, which is what turned
    # these into 500s once the blueprint was registered again.
    @patch("routes.financial_reporting_routes.FinancialReportingService")
    def test_get_reference_analysis_success(self, mock_service, client):
        mock_cursor = Mock()
        mock_cursor.fetchall.side_effect = [
            [{"Reknum": "1000", "AccountName": "Cash"}],
            [{"TransactionDate": "2023-01-01", "Amount": 100}],
            [{"jaar": 2023, "kwartaal": 1, "total_amount": 500}],
        ]
        mock_service.return_value.get_cursor.return_value.__enter__.return_value = (
            mock_cursor
        )
        mock_service.return_value.build_where_clause.return_value = ("1=1", [])

        response = client.get(
            "/api/reporting/reference-analysis?reference_number=REF&years=2023"
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(data["available_accounts"]) == 1
        assert len(data["transactions"]) == 1
        assert len(data["trend_data"]) == 1
