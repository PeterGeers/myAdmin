"""Unit tests for the mutaties cache eviction sweep (spec B3 / D7).

The bug: `_evict_inactive()` ran only as a side effect of `get_data()`, so a tenant that
stopped being queried kept its rows for ever. The sweep now has a periodic caller of its
own — deliberately, because the only other timer (the scalability manager's monitor) does
not exist when the manager is disabled.
"""

from unittest.mock import Mock, patch

import pytest

from mutaties_cache import run_eviction_sweep, start_eviction_sweeper


@pytest.fixture(autouse=True)
def _reset_sweeper_flag():
    import mutaties_cache as mc

    mc._sweeper_started = False
    yield
    mc._sweeper_started = False


class TestRunEvictionSweep:
    def test_reports_how_many_tenants_were_evicted(self):
        cache = Mock()
        cache.get_stats.side_effect = [{"tenants_loaded": 3}, {"tenants_loaded": 1}]
        with patch("mutaties_cache.get_cache", return_value=cache):
            assert run_eviction_sweep() == 2
        cache._evict_inactive.assert_called_once()

    def test_a_failing_sweep_never_raises(self):
        cache = Mock()
        cache.get_stats.side_effect = RuntimeError("stats unavailable")
        with patch("mutaties_cache.get_cache", return_value=cache):
            assert run_eviction_sweep() == 0

    def test_evicting_nothing_reports_zero(self):
        cache = Mock()
        cache.get_stats.side_effect = [{"tenants_loaded": 2}, {"tenants_loaded": 2}]
        with patch("mutaties_cache.get_cache", return_value=cache):
            assert run_eviction_sweep() == 0


class TestSweeperIsIdempotent:
    def test_starts_once(self):
        started = []

        def fake_thread(*_args, **_kwargs):
            started.append(1)
            return Mock()

        with patch("mutaties_cache.threading.Thread", side_effect=fake_thread):
            assert start_eviction_sweeper(interval_seconds=3600) is True
            assert start_eviction_sweeper(interval_seconds=3600) is False

        assert started == [1]

    def test_the_loop_calls_the_sweep(self):
        """Drive one iteration without sleeping for real."""
        runs = []

        def fake_sleep(_seconds):
            runs.append(1)
            if len(runs) > 1:
                raise SystemExit  # stop the daemon loop

        def capture_thread(target=None, **_kwargs):
            # Run the loop body inline; the second fake_sleep aborts it.
            try:
                target()
            except SystemExit:
                pass
            return Mock()

        with (
            patch("mutaties_cache.threading.Thread", side_effect=capture_thread),
            patch("mutaties_cache.time.sleep", side_effect=fake_sleep),
            patch("mutaties_cache.run_eviction_sweep") as sweep,
        ):
            start_eviction_sweeper(interval_seconds=1)

        assert sweep.call_count == 1


class TestWiredAtStartup:
    def test_app_starts_the_sweeper(self):
        from pathlib import Path

        source = (Path(__file__).resolve().parents[2] / "src" / "app.py").read_text()
        assert "start_eviction_sweeper()" in source

    def test_get_data_still_sweeps_on_read(self):
        """Existing behaviour kept: a read still opportunistically evicts (no regression)."""
        from pathlib import Path

        source = (
            Path(__file__).resolve().parents[2] / "src" / "mutaties_cache.py"
        ).read_text()
        assert "self._evict_inactive()" in source
