"""Unit tests for ``scalability_workers`` (AsyncProcessingManager + ResourceMonitor).

code-quality-fixes-2026-12-01 task 9 named ``scalability_workers`` as untested. It is the
concurrency/telemetry layer the reports and batch jobs lean on, so the assertions pin the
behaviour a silent regression would hide: batch order and per-item failure isolation, the
per-pool task counters the health endpoint reports, and the alert thresholds that decide
whether an operator ever hears about a saturated box.
"""

import threading
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import scalability_workers as sw


def _config(**overrides):
    base = {
        "io_thread_pool_size": 2,
        "cpu_thread_pool_size": 2,
        "async_queue_size": 10,
        "batch_processing_size": 2,
        "monitoring_interval_seconds": 60,
        "resource_alert_threshold": 0.8,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture
def manager():
    created = sw.AsyncProcessingManager(_config())
    yield created
    created.shutdown()


class TestAsyncProcessingManager:
    def test_batch_process_preserves_order_and_isolates_a_failing_item(self, manager):
        def process(item):
            if item == 3:
                raise ValueError("boom")
            return item * 10

        assert manager.batch_process([1, 2, 3, 4, 5], process) == [
            10,
            20,
            None,
            40,
            50,
        ]

    def test_batch_process_counts_one_operation_and_an_average_time(self, manager):
        manager.batch_process([1, 2], lambda x: x)

        stats = manager.get_processing_statistics()
        assert stats["tasks_processed"]["batch_operations"] == 1
        assert stats["performance"]["avg_processing_time"] >= 0

    def test_empty_batch_returns_early_without_touching_the_counters(self, manager):
        assert manager.batch_process([], lambda x: x) == []
        assert (
            manager.get_processing_statistics()["tasks_processed"]["batch_operations"]
            == 0
        )

    def test_io_and_cpu_submissions_increment_their_own_counters(self, manager):
        assert manager.submit_io_task(lambda: "io").result() == "io"
        assert manager.submit_cpu_task(lambda: "cpu").result() == "cpu"

        tasks = manager.get_processing_statistics()["tasks_processed"]
        assert tasks["io_tasks"] == 1
        assert tasks["cpu_tasks"] == 1

    def test_a_failing_task_propagates_and_is_not_counted(self, manager):
        def boom():
            raise RuntimeError("task failed")

        future = manager.submit_io_task(boom)

        with pytest.raises(RuntimeError, match="task failed"):
            future.result()
        assert manager.get_processing_statistics()["tasks_processed"]["io_tasks"] == 0

    def test_statistics_expose_the_configured_pool_sizes_and_queue_depths(
        self, manager
    ):
        stats = manager.get_processing_statistics()

        assert stats["thread_pools"]["io_workers"] == 2
        assert stats["thread_pools"]["cpu_workers"] == 2
        assert stats["thread_pools"]["process_workers"] >= 1
        assert stats["performance"]["queue_sizes"] == {"io_queue": 0, "cpu_queue": 0}


def _monitor(**config_overrides):
    """A ResourceMonitor that has NOT started its background thread (deterministic tests)."""
    monitor = sw.ResourceMonitor.__new__(sw.ResourceMonitor)
    monitor.config = _config(**config_overrides)
    monitor.monitoring_active = False
    monitor.monitoring_thread = None
    monitor.metrics_history = []
    monitor.alerts = []
    monitor.lock = threading.Lock()
    return monitor


def _metrics(cpu=10.0, memory=20.0, rss=100.0):
    return {
        "timestamp": datetime.now(),
        "cpu_percent": cpu,
        "memory": {"percent_used": memory, "process_rss_mb": rss},
    }


class TestResourceMonitorAlerts:
    def test_a_quiet_box_generates_no_alerts(self):
        monitor = _monitor()

        monitor._check_resource_alerts(_metrics())

        assert monitor.alerts == []

    def test_cpu_and_memory_over_the_threshold_raise_warnings(self):
        monitor = _monitor()

        monitor._check_resource_alerts(_metrics(cpu=90.0, memory=85.0))

        assert [a["type"] for a in monitor.alerts] == ["cpu_high", "memory_high"]
        assert all(a["severity"] == "warning" for a in monitor.alerts)

    def test_process_memory_over_1gb_raises_an_info_alert(self):
        monitor = _monitor()

        monitor._check_resource_alerts(_metrics(rss=1500.0))

        assert [a["type"] for a in monitor.alerts] == ["process_memory_high"]
        assert monitor.alerts[0]["severity"] == "info"

    def test_alert_history_is_capped_at_one_hundred(self):
        monitor = _monitor()
        monitor.alerts = [
            {
                "type": "cpu_high",
                "message": "old",
                "severity": "warning",
                "timestamp": datetime.now(),
            }
        ] * 100

        monitor._check_resource_alerts(_metrics(cpu=99.0))

        assert len(monitor.alerts) == 100


class TestResourceMonitorReads:
    def test_current_metrics_is_empty_before_the_first_sample(self):
        assert _monitor().get_current_metrics() == {}

    def test_current_metrics_returns_the_latest_sample(self):
        monitor = _monitor()
        monitor.metrics_history = [_metrics(cpu=1.0), _metrics(cpu=2.0)]

        assert monitor.get_current_metrics()["cpu_percent"] == 2.0

    def test_summary_is_empty_without_history(self):
        assert _monitor().get_metrics_summary() == {}

    def test_summary_computes_avg_max_min_and_recent_alerts(self):
        monitor = _monitor()
        now = datetime.now()
        monitor.metrics_history = [
            {
                **_metrics(cpu=10.0, memory=40.0),
                "timestamp": now - timedelta(minutes=5),
            },
            {**_metrics(cpu=30.0, memory=60.0), "timestamp": now},
        ]
        monitor.alerts = [
            {
                "type": "cpu_high",
                "message": "recent",
                "severity": "warning",
                "timestamp": now,
            },
            {
                "type": "cpu_high",
                "message": "old",
                "severity": "warning",
                "timestamp": now - timedelta(hours=2),
            },
        ]

        summary = monitor.get_metrics_summary()

        assert summary["time_range"]["data_points"] == 2
        assert summary["cpu"] == {
            "avg_percent": 20.0,
            "max_percent": 30.0,
            "min_percent": 10.0,
        }
        assert summary["memory"]["avg_percent"] == 50.0
        assert summary["alerts"]["total_alerts"] == 2
        assert [a["message"] for a in summary["alerts"]["recent_alerts"]] == ["recent"]

    def test_start_monitoring_does_not_start_a_second_thread(self):
        monitor = _monitor()
        monitor.monitoring_active = True

        with patch("scalability_workers.threading.Thread") as thread_class:
            monitor.start_monitoring()

        thread_class.assert_not_called()
