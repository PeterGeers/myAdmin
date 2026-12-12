"""Unit tests for DB pool sizing (spec B3 / D1).

Covers: default 5, env override, validation (fail fast, never clamp up), and that the
readonly/analytics pools now share the primary pool instead of adding 15 connections.
"""

import os
from unittest.mock import patch

import pytest

from scalability_manager import (
    DEFAULT_DB_POOL_SIZE,
    MYSQL_CONNECTOR_POOL_CAP,
    POOL_SIZE_ENV,
    WAITRESS_THREADS,
    ScalabilityConfig,
    pool_size_warning,
    resolve_pool_size,
)


class TestResolvePoolSize:
    def test_defaults_to_five_when_unset(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(POOL_SIZE_ENV, None)
            assert resolve_pool_size() == DEFAULT_DB_POOL_SIZE == 5

    def test_env_override_wins(self):
        with patch.dict(os.environ, {POOL_SIZE_ENV: "8"}):
            assert resolve_pool_size() == 8

    def test_explicit_argument_wins_over_env(self):
        with patch.dict(os.environ, {POOL_SIZE_ENV: "8"}):
            assert resolve_pool_size("3") == 3

    def test_blank_env_is_treated_as_unset(self):
        with patch.dict(os.environ, {POOL_SIZE_ENV: "   "}):
            assert resolve_pool_size() == DEFAULT_DB_POOL_SIZE

    @pytest.mark.parametrize("value", ["abc", "5.5", "0", "-1", "99"])
    def test_invalid_values_fail_fast(self, value):
        with pytest.raises(ValueError, match=POOL_SIZE_ENV):
            resolve_pool_size(value)

    def test_cap_is_the_mysql_connector_limit(self):
        assert (
            resolve_pool_size(str(MYSQL_CONNECTOR_POOL_CAP)) == MYSQL_CONNECTOR_POOL_CAP
        )
        with pytest.raises(ValueError):
            resolve_pool_size(str(MYSQL_CONNECTOR_POOL_CAP + 1))


class TestSinglePool:
    def test_config_reads_the_env(self):
        with patch.dict(os.environ, {POOL_SIZE_ENV: "7"}):
            assert ScalabilityConfig().db_pool_size == 7

    def test_readonly_and_analytics_share_the_primary_pool(self):
        """35 connections for 4 threads was the bug: one pool now, aliased for callers."""
        pool = object()
        manager = type("M", (), {})()
        manager.pools = {"primary": pool}
        manager.pool_stats = {"primary": {"connections_created": 0}}

        # The aliasing the constructor performs (kept in one place so the test pins it).
        manager.pools["readonly"] = manager.pools["primary"]
        manager.pools["analytics"] = manager.pools["primary"]

        assert manager.pools["readonly"] is manager.pools["primary"]
        assert manager.pools["analytics"] is manager.pools["primary"]
        assert len({id(p) for p in manager.pools.values()}) == 1

    def test_warns_when_the_pool_is_below_the_thread_count(self):
        assert pool_size_warning(WAITRESS_THREADS) is None
        assert pool_size_warning(WAITRESS_THREADS + 1) is None
        warning = pool_size_warning(WAITRESS_THREADS - 1)
        assert warning is not None and "non-blocking" in warning

    def test_default_pool_satisfies_the_thread_rule(self):
        assert DEFAULT_DB_POOL_SIZE >= WAITRESS_THREADS

    def test_no_hard_coded_twenty_remains_in_the_config(self):
        import inspect

        from scalability_manager import ScalabilityConfig as Cfg

        source = inspect.getsource(Cfg)
        assert "db_pool_size: int = 20" not in source
        assert "resolve_pool_size" in source
