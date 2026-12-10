"""Unit tests for the truthful pool switch and `/api/health` database block (spec B3 / D2, D3).

The bug these pin: `app.py` kept a local `scalability_manager = None` (printing
"disabled") while `DatabaseManager._use_scalability` built a manager with 35 connections,
so `/api/health` reported `manager_active=false` next to a live pool.
"""

from unittest.mock import Mock, patch

import pytest

from services import database_connection as dc


@pytest.fixture(autouse=True)
def _reset_health_cache():
    from routes import system_health_routes as health

    health._db_stats_cache = None
    health._db_stats_cached_at = 0.0
    yield
    health._db_stats_cache = None
    health._db_stats_cached_at = 0.0


class TestPoolIntrospection:
    def test_manager_kind_and_size(self):
        manager = Mock()
        manager.config.db_pool_size = 5
        with patch.object(dc, "_dbm") as dbm:
            dbm.return_value = Mock(_scalability_manager=manager, _use_legacy_pool=True)
            assert dc.scalability_manager_ref() is manager
            assert dc.pool_kind() == "manager"
            assert dc.pool_size() == 5

    def test_legacy_kind_uses_the_configured_size(self):
        with patch.object(dc, "_dbm") as dbm:
            dbm.return_value = Mock(_scalability_manager=None, _use_legacy_pool=True)
            assert dc.pool_kind() == "legacy"
            assert (
                dc.pool_size() == 5
            )  # DB_POOL_SIZE default, the same value legacy is built with

    def test_unknown_when_no_pool_exists_yet(self):
        with patch.object(dc, "_dbm") as dbm:
            dbm.return_value = Mock(_scalability_manager=None, _use_legacy_pool=False)
            assert dc.pool_kind() == "unknown"


class TestDatabaseStats:
    def _db(self, threads=6, idle=5):
        db = Mock()
        db.execute_query.side_effect = [[{"Value": str(threads)}], [{"idle": idle}]]
        return db

    def test_reports_kind_size_threads_and_idle(self):
        from routes.system_health_routes import _collect_database_stats

        with (
            patch.object(dc, "_dbm") as dbm,
            patch(
                "routes.system_health_routes.DatabaseManager", return_value=self._db()
            ),
        ):
            dbm.return_value = Mock(_scalability_manager=None, _use_legacy_pool=True)
            stats = _collect_database_stats()

        assert stats["pool_kind"] == "legacy"
        assert stats["pool_size"] == 5
        assert stats["connections_alarm_per_instance"] == 6.0  # 5 x 1.2
        assert stats["connections_alarm_formula"] == "pool_size x live_instances x 1.2"
        assert stats["threads_connected"] == 6
        assert stats["idle_connections"] == 5
        assert "error" not in stats

    def test_is_cached_for_thirty_seconds(self):
        from routes import system_health_routes as health

        db = self._db()
        with (
            patch.object(dc, "_dbm") as dbm,
            patch("routes.system_health_routes.DatabaseManager", return_value=db),
        ):
            dbm.return_value = Mock(_scalability_manager=None, _use_legacy_pool=True)
            health._collect_database_stats()
            health._collect_database_stats()

        # One probe pair in total: the second call came from the cache.
        assert db.execute_query.call_count == 2

    def test_a_failing_probe_never_breaks_health(self):
        from routes.system_health_routes import _collect_database_stats

        broken = Mock()
        broken.execute_query.side_effect = RuntimeError("processlist denied")
        with (
            patch.object(dc, "_dbm") as dbm,
            patch("routes.system_health_routes.DatabaseManager", return_value=broken),
        ):
            dbm.return_value = Mock(_scalability_manager=None, _use_legacy_pool=True)
            stats = _collect_database_stats()

        assert stats["pool_kind"] == "legacy"
        assert stats["threads_connected"] is None
        assert "processlist denied" in stats["error"]


class TestHealthPayload:
    def test_manager_active_reflects_reality(self):
        from routes import system_health_routes as health

        manager = Mock()
        manager.config.db_pool_size = 5
        manager.get_health_status.return_value = {
            "health_score": 90,
            "status": "healthy",
            "scalability_ready": True,
        }

        app = __import__("flask").Flask(__name__)
        app.register_blueprint(health.system_health_bp)
        with (
            patch.object(dc, "_dbm") as dbm,
            patch.object(
                health, "_collect_database_stats", return_value={"pool_kind": "manager"}
            ),
            patch.object(health, "_collect_cache_stats", return_value={}),
            patch.object(health, "_collect_process_stats", return_value={}),
        ):
            dbm.return_value = Mock(
                _scalability_manager=manager, _use_legacy_pool=False
            )
            payload = app.test_client().get("/api/health").get_json()

        assert payload["scalability"]["manager_active"] is True
        assert payload["database"] == {"pool_kind": "manager"}

    def test_set_scalability_manager_is_a_harmless_no_op(self):
        from routes.system_health_routes import set_scalability_manager

        assert set_scalability_manager(object()) is None


class TestSingleSourceOfTruth:
    def test_app_no_longer_pretends_the_manager_is_off(self):
        """Read app.py as text: importing the app module builds the whole Flask app."""
        import re
        from pathlib import Path

        source = (Path(__file__).resolve().parents[2] / "src" / "app.py").read_text()
        assert "Scalability Manager disabled" not in source
        assert not re.search(r"^\s*scalability_manager = None", source, re.MULTILINE)
        assert "database pool:" in source

    def test_flag_is_read_where_the_manager_is_created(self):
        import inspect

        source = inspect.getsource(dc)
        assert "_use_scalability" in source


class TestLifecycleDecision:
    def test_no_dead_gunicorn_configuration(self):
        """gunicorn is not installed; a conf file with workers=8, threads=25 was fiction (D6)."""
        from pathlib import Path

        backend = Path(__file__).resolve().parents[2]
        assert not (backend / "src" / "gunicorn.conf.py").exists()
        railway = (backend / "railway.toml").read_text()
        assert "waitress-serve" in railway

    def test_no_gunicorn_vars_left_in_the_vulture_whitelist(self):
        from pathlib import Path

        whitelist = (
            Path(__file__).resolve().parents[2] / "vulture_whitelist.py"
        ).read_text()
        assert "gunicorn.conf.py" not in whitelist
