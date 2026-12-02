"""Unit tests for the ``services.media_asset`` concern mixins.

code-quality-fixes-2026-12-01 task 9 named the media-asset package's five mixin modules
(``lifecycle`` / ``reconcile`` / ``helpers`` / ``import_ops`` / ``store_register``) as
untested. They carry the money-adjacent and data-integrity behaviour of the asset registry:
retention windows that decide when a tenant's file becomes deletable, the reconciliation
report (consistent vs missing vs unregistered), orphan transitions, and the reference
attach/detach rules that flip an asset back to ACTIVE or mark it ORPHAN.

These tests drive the REAL ``MediaAssetService`` (the mixins composed as in production) over
a mocked ``DatabaseManager`` + ``ParameterService`` — no AWS, no MySQL — so they assert the
branch decisions, not just that the methods import.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from db_exceptions import IntegrityError
from services.media_asset_service import MediaAssetService


@pytest.fixture(autouse=True)
def _asset_env(monkeypatch):
    """Bucket env vars + a mocked boto3 module (resolved through the service module)."""
    monkeypatch.setenv("S3_SHARED_BUCKET", "shared-bucket")
    monkeypatch.setenv("LANDING_PAGES_BUCKET", "landing-bucket")
    with patch("services.media_asset_service.boto3") as boto3_module:
        boto3_module.client.return_value = MagicMock()
        yield boto3_module


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def ps():
    return MagicMock()


@pytest.fixture
def service(db, ps):
    return MediaAssetService(db, parameter_service=ps)


def _tx(db, cursor):
    """Make ``db.transaction()`` yield ``(cursor, conn)`` like DatabaseManager does."""
    cm = MagicMock()
    cm.__enter__.return_value = (cursor, MagicMock())
    cm.__exit__.return_value = False
    db.transaction.return_value = cm
    return cursor


# ============================================================================
# lifecycle.py — retention windows (WHEN a file becomes deletable) and stats math
# ============================================================================


class TestTransitionEligible:
    def test_landing_pages_transition_uses_the_media_specific_window(
        self, service, db, ps
    ):
        # Two landing-pages windows exist: 7 days for web/document, 30 for image/video.
        # A single shared window would either delete media too early or keep stale HTML.
        ps.get_param.side_effect = lambda ns, key, tenant=None: {
            "invoices_days": 365,
            "branding_days": 180,
            "templates_days": 90,
            "landing_pages_days": 7,
            "landing_pages_media_days": 30,
        }.get(key)
        db.execute_query.side_effect = [3, 4, 5, 1, 2]

        result = service.transition_eligible("t1")

        assert result == {"success": True, "transitioned": 3 + 4 + 5 + 1 + 2}
        calls = db.execute_query.call_args_list
        assert (
            len(calls) == 5
        )  # invoices, branding, templates, landing-web, landing-media
        landing_params = [c.args[1] for c in calls if c.args[1][1] == "landing-pages"]
        assert [p[2] for p in landing_params] == [7, 30]

    def test_missing_tenant_parameter_falls_back_to_the_30_day_guard(
        self, service, db, ps
    ):
        # _get_retention_days must never return None — a NULL interval would make the SQL
        # comparison never true, silently freezing deletion forever.
        ps.get_param.return_value = None
        db.execute_query.return_value = 0

        result = service.transition_eligible("t1")

        assert result["transitioned"] == 0
        for call in db.execute_query.call_args_list:
            assert call.args[1][-1] == 30

    def test_every_update_is_a_committed_write(self, service, db, ps):
        ps.get_param.return_value = 90
        db.execute_query.return_value = 0

        service.transition_eligible("t1")

        for call in db.execute_query.call_args_list:
            assert call.kwargs["fetch"] is False
            assert call.kwargs["commit"] is True


class TestRetentionSettings:
    def test_settings_report_tenant_override_vs_system_default(self, service, ps):
        # Source matters to the UI: an operator must be able to tell an inherited default
        # from a deliberate tenant override.
        ps._resolve_from_db.side_effect = lambda scope, sid, ns, key: (
            14 if key == "invoices_days" else None
        )

        result = service.get_retention_settings("t1")

        assert result["success"] is True
        assert result["data"]["invoices_days"] == {
            "value": 14,
            "source": "tenant_override",
        }
        default_entry = result["data"]["branding_days"]
        assert default_entry["source"] == "system_default"
        assert isinstance(default_entry["value"], int)
        assert set(result["data"]) == set(service.RETENTION_KEYS)

    def test_update_rejects_a_key_outside_the_retention_allowlist(self, service, ps):
        with pytest.raises(ValueError, match="Invalid retention keys: bogus_days"):
            service.update_retention_settings("t1", {"bogus_days": 10})
        ps.set_param.assert_not_called()

    @pytest.mark.parametrize("bad_value", [0, -5, "7", None])
    def test_update_rejects_a_non_positive_or_non_numeric_value(
        self, service, ps, bad_value
    ):
        with pytest.raises(ValueError, match="must be a positive integer"):
            service.update_retention_settings("t1", {"branding_days": bad_value})
        ps.set_param.assert_not_called()

    def test_update_saves_positive_values_as_tenant_scoped_numbers(self, service, ps):
        result = service.update_retention_settings(
            "t1", {"invoices_days": 400, "branding_days": 12.0}
        )

        assert result == {
            "success": True,
            "updated": ["invoices_days", "branding_days"],
        }
        calls = ps.set_param.call_args_list
        assert [c.kwargs["key"] for c in calls] == ["invoices_days", "branding_days"]
        assert [c.kwargs["value"] for c in calls] == [400, 12]
        assert all(c.kwargs["scope"] == "tenant" for c in calls)
        assert all(c.kwargs["scope_id"] == "t1" for c in calls)
        assert all(c.kwargs["namespace"] == "asset_retention" for c in calls)
        assert all(c.kwargs["value_type"] == "number" for c in calls)


class TestDashboardStats:
    def test_status_storage_and_orphan_math(self, service, db):
        db.execute_query.side_effect = [
            [
                {"status": "ACTIVE", "cnt": 7},
                {"status": "ORPHAN", "cnt": 2},
                {"status": "DELETION_ELIGIBLE", "cnt": 1},
            ],
            [
                {"category": "invoices", "cnt": 6, "total_bytes": 2048},
                {"category": "branding", "cnt": 4, "total_bytes": 512},
            ],
            [
                {
                    "id": "ast_1",
                    "original_filename": "old.pdf",
                    "file_size": 100,
                    "orphaned_at": "2026-01-01",
                    "days_orphaned": 30,
                },
                {
                    "id": "ast_2",
                    "original_filename": "new.pdf",
                    "file_size": 50,
                    "orphaned_at": "2026-06-01",
                    "days_orphaned": None,
                },
            ],
        ]

        data = service.get_dashboard_stats("t1")["data"]

        assert data["total_assets"] == 10
        assert data["active_assets"] == 7
        assert data["orphaned_assets"] == 2
        assert data["deletion_eligible"] == 1
        assert data["storage_by_category"]["invoices"] == {"count": 6, "bytes": 2048}
        assert data["storage_by_category"]["branding"] == {"count": 4, "bytes": 512}
        # A NULL DATEDIFF (a just-orphaned row) must render as 0, never None.
        assert data["top_orphans"][1]["days_orphaned"] == 0

    def test_last_scan_timestamp_comes_from_the_in_memory_cache(self, service, db):
        db.execute_query.side_effect = [[], [], []]
        service._last_reconciliation["t1"] = {"timestamp": "2026-12-02T10:00:00Z"}

        data = service.get_dashboard_stats("t1")["data"]

        assert data["last_scan_at"] == "2026-12-02T10:00:00Z"
        assert data["total_assets"] == 0


# ============================================================================
# reconcile.py — the consistency report (the operator's answer to "did we lose a file?")
# ============================================================================


class TestReconciliationReport:
    def test_consistent_is_total_registry_minus_missing(self, service):
        summary = service._build_reconciliation_report(
            "t1",
            {
                "total_registry": 10,
                "missing": [{"id": "a"}, {"id": "b"}],
                "unregistered": [{"key": "x"}],
            },
            {"stale_removed": 3},
            {"transitioned": 2},
        )

        assert summary["administration"] == "t1"
        assert summary["total_assets"] == 10
        assert summary["consistent"] == 8
        assert summary["missing"] == 2
        assert summary["unregistered"] == 1
        assert summary["stale_references"] == 3
        assert summary["newly_eligible"] == 2
        # The timestamp must be a parseable ISO-8601 UTC instant (it is shown in the UI).
        datetime.strptime(summary["timestamp"], "%Y-%m-%dT%H:%M:%SZ")

    def test_report_defaults_to_zero_for_absent_phase_keys(self, service):
        summary = service._build_reconciliation_report("t1", {}, {}, {})

        assert summary["total_assets"] == 0
        assert summary["consistent"] == 0
        assert summary["stale_references"] == 0
        assert summary["newly_eligible"] == 0

    def test_run_reconciliation_composes_phases_and_caches_the_summary(
        self, service, monkeypatch
    ):
        monkeypatch.setattr(
            service,
            "_reconcile_s3_scan",
            lambda tenant: {
                "total_registry": 2,
                "missing": [],
                "unregistered": [],
            },
        )
        monkeypatch.setattr(
            service, "_reconcile_references", lambda tenant: {"stale_removed": 1}
        )
        monkeypatch.setattr(
            service, "transition_eligible", lambda tenant: {"transitioned": 4}
        )

        result = service.run_reconciliation("t1")

        assert result["success"] is True
        assert result["tenant"] == "t1"
        assert result["phase1"]["total_registry"] == 2
        assert result["phase3"]["transitioned"] == 4
        assert result["summary"]["stale_references"] == 1
        # The summary is what the dashboard later reads — it must be cached under the tenant.
        assert service._last_reconciliation["t1"] == result["summary"]

    def test_progress_generator_yields_every_phase_then_a_complete_event(
        self, service, monkeypatch
    ):
        monkeypatch.setattr(
            service, "_reconcile_s3_scan", lambda tenant: {"total_registry": 1}
        )
        monkeypatch.setattr(
            service, "_reconcile_references", lambda tenant: {"stale_removed": 0}
        )
        monkeypatch.setattr(
            service, "transition_eligible", lambda tenant: {"transitioned": 0}
        )

        events = list(service.run_reconciliation_with_progress("t1"))

        assert [e["phase"] for e in events] == [
            "scanning_s3",
            "checking_registry",
            "verifying_references",
            "transitioning",
            "complete",
        ]
        assert [e["type"] for e in events] == ["progress"] * 4 + ["complete"]
        assert events[-1]["summary"]["administration"] == "t1"


# ============================================================================
# store_register.py — reference attach/detach drives the ACTIVE <-> ORPHAN flip
# ============================================================================


class TestAttachDetach:
    def test_attach_missing_asset_returns_error(self, service, db):
        cursor = MagicMock()
        cursor.fetchone.return_value = None
        _tx(db, cursor)

        assert service.attach("t1", "ast_x", "invoice", "42") == {
            "success": False,
            "error": "Asset not found",
        }

    def test_attach_reverts_an_orphan_back_to_active(self, service, db):
        cursor = MagicMock()
        cursor.fetchone.return_value = {"status": "ORPHAN"}
        _tx(db, cursor)

        result = service.attach("t1", "ast_1", "invoice", "42")

        assert result["status"] == "ACTIVE"
        sqls = [c.args[0] for c in cursor.execute.call_args_list]
        assert any("SET status = 'ACTIVE'" in sql for sql in sqls)

    def test_attach_is_idempotent_when_the_reference_already_exists(self, service, db):
        cursor = MagicMock()
        cursor.fetchone.return_value = {"status": "ACTIVE"}
        cursor.execute.side_effect = [None, IntegrityError("duplicate"), None]
        _tx(db, cursor)

        result = service.attach("t1", "ast_1", "invoice", "42")

        assert result["success"] is True
        assert result["status"] == "ACTIVE"

    def test_detach_last_reference_marks_the_asset_orphan(self, service, db):
        cursor = MagicMock()
        cursor.rowcount = 1
        cursor.fetchone.side_effect = [{"status": "ACTIVE"}, {"cnt": 0}]
        _tx(db, cursor)

        result = service.detach("t1", "ast_1", "invoice", "42")

        assert result["success"] is True
        sqls = [c.args[0] for c in cursor.execute.call_args_list]
        assert any("SET status = 'ORPHAN'" in sql for sql in sqls)

    def test_detach_keeps_status_when_references_remain(self, service, db):
        cursor = MagicMock()
        cursor.rowcount = 1
        cursor.fetchone.side_effect = [{"status": "ACTIVE"}, {"cnt": 2}]
        _tx(db, cursor)

        service.detach("t1", "ast_1", "invoice", "42")

        sqls = [c.args[0] for c in cursor.execute.call_args_list]
        assert not any("SET status = 'ORPHAN'" in sql for sql in sqls)

    def test_detach_missing_reference_returns_error(self, service, db):
        cursor = MagicMock()
        cursor.rowcount = 0
        cursor.fetchone.side_effect = [{"status": "ACTIVE"}]
        _tx(db, cursor)

        assert service.detach("t1", "ast_1", "invoice", "42") == {
            "success": False,
            "error": "Reference not found",
        }


# ============================================================================
# import_ops.py + helpers.py — S3 listing edge cases, non-blocking dedupe, URL cache
# ============================================================================


class TestImportOps:
    def test_mark_unreferenced_orphans_pins_the_tenant_and_uses_migrated_at(
        self, service, db
    ):
        db.execute_query.return_value = 3

        assert service.mark_unreferenced_as_orphans("t1") == {
            "success": True,
            "orphaned": 3,
        }
        sql, params = db.execute_query.call_args.args
        assert "migrated_at IS NOT NULL" in sql
        assert "NOT EXISTS" in sql
        assert params == ("t1", "t1")
        assert db.execute_query.call_args.kwargs["commit"] is True

    def test_list_s3_objects_detailed_drops_zero_byte_folder_markers(
        self, service, _asset_env
    ):
        paginator = _asset_env.client.return_value.get_paginator.return_value
        paginator.paginate.return_value = [
            {
                "Contents": [
                    {"Key": "t1/invoices/.folder", "Size": 0},
                    {"Key": "t1/invoices/ast_1_a.pdf", "Size": 10},
                ]
            }
        ]

        objects = service._list_s3_objects_detailed("bucket", "t1/invoices/")

        assert objects == [{"key": "t1/invoices/ast_1_a.pdf", "size": 10}]

    def test_list_s3_objects_detailed_swallows_a_client_error(
        self, service, _asset_env
    ):
        from botocore.exceptions import ClientError

        paginator = _asset_env.client.return_value.get_paginator.return_value
        paginator.paginate.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "no"}}, "ListObjectsV2"
        )

        assert service._list_s3_objects_detailed("bucket", "prefix") == []


class TestHelperBranches:
    def test_presigned_url_is_reused_within_the_ttl(self, service, _asset_env):
        client = _asset_env.client.return_value
        client.generate_presigned_url.return_value = "https://signed"
        asset = {"id": "ast_1", "bucket": "b", "s3_key": "k"}

        assert service._get_presigned_url(asset) == "https://signed"
        assert service._get_presigned_url(asset) == "https://signed"
        assert client.generate_presigned_url.call_count == 1

    def test_presigned_url_is_refreshed_inside_the_ten_minute_margin(
        self, service, _asset_env
    ):
        client = _asset_env.client.return_value
        client.generate_presigned_url.side_effect = ["u1", "u2"]
        asset = {"id": "ast_1", "bucket": "b", "s3_key": "k"}

        assert service._get_presigned_url(asset, ttl=3600) == "u1"
        # 9 minutes of validity left is INSIDE the 10-minute safety margin → regenerate.
        service._presigned_cache["ast_1"] = (
            "u1",
            datetime.now(timezone.utc) + timedelta(minutes=9),
        )
        assert service._get_presigned_url(asset, ttl=3600) == "u2"
        assert client.generate_presigned_url.call_count == 2

    def test_retention_parameter_key_mapping(self):
        assert (
            MediaAssetService._retention_param_key("invoices", "document")
            == "invoices_days"
        )
        assert (
            MediaAssetService._retention_param_key("landing-pages", "web_content")
            == "landing_pages_days"
        )
        assert (
            MediaAssetService._retention_param_key("landing-pages", "image")
            == "landing_pages_media_days"
        )
        assert (
            MediaAssetService._retention_param_key("landing-pages", "video")
            == "landing_pages_media_days"
        )

    def test_duplicate_check_is_non_blocking_on_a_db_failure(self, service, db):
        db.execute_query.side_effect = RuntimeError("db down")

        assert service._check_duplicate("t1", "ast_1", "hash") is None

    def test_duplicate_check_returns_the_earliest_matching_asset(self, service, db):
        db.execute_query.return_value = [{"id": "ast_0", "original_filename": "x.pdf"}]

        assert service._check_duplicate("t1", "ast_1", "hash") == {
            "asset_id": "ast_0",
            "original_filename": "x.pdf",
        }
