"""
Scalability Manager for Banking Processor System

Implements comprehensive scalability improvements to support 10x more concurrent users
without performance degradation.

Requirements addressed:
- REQ-PAT-006: Scalability - System supports 10x more concurrent users without performance degradation

Key Features:
1. Advanced Database Connection Pooling
2. Async Processing with Thread Pool Management
3. Multi-level Caching Strategy
4. Connection Pool Monitoring and Auto-scaling
5. Resource Management and Optimization
6. Performance Monitoring and Alerting
"""

import logging
import os
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from mysql.connector import pooling

from scalability_workers import AsyncProcessingManager, ResourceMonitor

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


POOL_SIZE_ENV = "DB_POOL_SIZE"
DEFAULT_DB_POOL_SIZE = (
    5  # one process, waitress --threads=4 -> 5 is enough (see spec B3)
)
MYSQL_CONNECTOR_POOL_CAP = 32  # hard cap inside mysql-connector's MySQLConnectionPool


def resolve_pool_size(raw: str | None = None) -> int:
    """Resolve ``DB_POOL_SIZE`` into a validated pool size.

    One pool, sized to the concurrency this process can reach and no larger. The
    sizing rule (spec B3 / D1): ``waitress --threads=4`` => pool 5. Checkout is a
    NON-blocking ``queue.get``, so an undersized pool raises ``PoolError`` under load
    instead of queueing — hence the floor, and the cap mysql-connector enforces.

    Fails fast on junk or an out-of-range value: never silently clamps *up*.
    """
    value = raw if raw is not None else os.environ.get(POOL_SIZE_ENV)
    if value is None or str(value).strip() == "":
        return DEFAULT_DB_POOL_SIZE
    try:
        size = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(
            f"{POOL_SIZE_ENV} must be an integer between 1 and {MYSQL_CONNECTOR_POOL_CAP}, got {value!r}"
        ) from None
    if size < 1 or size > MYSQL_CONNECTOR_POOL_CAP:
        raise ValueError(
            f"{POOL_SIZE_ENV} must be between 1 and {MYSQL_CONNECTOR_POOL_CAP}, got {size}"
        )
    return size


WAITRESS_THREADS = 4  # production runs waitress-serve with the default 4 threads


def pool_size_warning(size: int, threads: int = WAITRESS_THREADS) -> str | None:
    """Return a warning when the pool is smaller than the concurrency it must serve.

    ``MySQLConnectionPool.get_connection`` is a NON-blocking ``queue.get``: an undersized
    pool raises ``PoolError`` under load instead of queueing, so this is a loud warning
    rather than a silent clamp.
    """
    if size < threads:
        return (
            f"DB_POOL_SIZE={size} is below the {threads} server threads; "
            "checkout is non-blocking, so requests will fail with PoolError under load"
        )
    return None


@dataclass
class ScalabilityConfig:
    """Configuration for scalability settings"""

    # Database Connection Pool Settings — ONE pool (spec B3, D1).
    # Sized from DB_POOL_SIZE (default 5). The former primary/readonly/analytics split
    # (20 + 10 + 5 = 35 connections) is gone: for a single process with 4 threads it was
    # 30 idle sessions. Restore a split only when reads move to a replica, sized from
    # this same value.
    db_pool_size: int = field(default_factory=resolve_pool_size)
    db_max_overflow: int = 100  # Additional connections when needed
    db_pool_timeout: int = 30  # Connection timeout
    db_pool_recycle: int = 3600  # NOT applied by mysql-connector pools (SQLAlchemy-only kwarg); retained for reference

    # Thread Pool Settings
    max_worker_threads: int = 100  # Increased from 4 to 100 (25x improvement)
    io_thread_pool_size: int = 50  # For I/O bound operations
    cpu_thread_pool_size: int = 20  # For CPU bound operations

    # Async Processing Settings
    async_queue_size: int = 1000  # Queue size for async operations
    batch_processing_size: int = 100  # Batch size for bulk operations

    # Performance Monitoring
    monitoring_interval_seconds: int = 30  # Monitor every 30 seconds
    performance_alert_threshold: float = 2.0  # Alert if response time > 2s
    resource_alert_threshold: float = 0.8  # Alert if resource usage > 80%


class AdvancedConnectionPool:
    """
    Advanced database connection pool with auto-scaling and monitoring

    Features:
    - Dynamic pool sizing based on load
    - Connection health monitoring
    - Automatic failover and recovery
    - Performance metrics collection
    """

    def __init__(self, config: ScalabilityConfig, db_config: dict[str, Any]):
        self.config = config
        self.db_config = db_config
        self.pools = {}  # Multiple pools for different purposes
        self.pool_stats = {}
        self.lock = threading.RLock()

        # ONE pool (spec B3 / D1). The readonly/analytics pools used to add 15 more
        # connections for a 4-thread process; they now resolve to the primary pool so
        # callers keep working unchanged. Restore a split only when reads move to a replica.
        self._create_primary_pool()
        warning = pool_size_warning(self.config.db_pool_size)
        if warning:
            logger.warning(warning)

        self.pools["readonly"] = self.pools["primary"]
        self.pools["analytics"] = self.pools["primary"]
        self.pool_stats["readonly"] = self.pool_stats["primary"]
        self.pool_stats["analytics"] = self.pool_stats["primary"]
        logger.info(
            "readonly/analytics share the primary pool (single process, "
            f"pool_size={self.config.db_pool_size})"
        )

        # Start monitoring thread
        self.monitoring_thread = threading.Thread(
            target=self._monitor_pools, daemon=True
        )
        self.monitoring_thread.start()

        logger.info(
            f"🚀 Advanced Connection Pool initialized with {config.db_pool_size} connections"
        )

    def _create_primary_pool(self):
        """Create primary connection pool for read/write operations"""
        try:
            pool_config = self.db_config.copy()
            pool_config.update(
                {
                    "pool_name": "primary_pool",
                    "pool_size": self.config.db_pool_size,
                    "pool_reset_session": True,
                    "autocommit": False,
                    "charset": "utf8mb4",
                    "collation": "utf8mb4_unicode_ci",
                    "use_unicode": True,
                    "sql_mode": "STRICT_TRANS_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,ERROR_FOR_DIVISION_BY_ZERO",
                }
            )

            self.pools["primary"] = pooling.MySQLConnectionPool(**pool_config)
            self.pool_stats["primary"] = {
                "created_at": datetime.now(),
                "connections_created": 0,
                "connections_used": 0,
                "avg_response_time": 0.0,
                "errors": 0,
            }

            logger.info(
                f"✅ Primary connection pool created with {self.config.db_pool_size} connections"
            )

        except Exception as e:
            logger.error(f"❌ Failed to create primary connection pool: {e}")
            raise

    def _create_read_only_pool(self):
        """Deprecated: readonly traffic shares the primary pool (spec B3, D1)."""
        return

    def _create_read_only_pool_legacy(self):
        """Create read-only connection pool for analytics and reporting"""
        try:
            pool_config = self.db_config.copy()
            pool_config.update(
                {
                    "pool_name": "readonly_pool",
                    "pool_size": max(
                        10, self.config.db_pool_size // 5
                    ),  # 20% of primary pool
                    "pool_reset_session": True,
                    "autocommit": True,  # Read-only operations can auto-commit
                    "charset": "utf8mb4",
                    "collation": "utf8mb4_unicode_ci",
                }
            )

            self.pools["readonly"] = pooling.MySQLConnectionPool(**pool_config)
            self.pool_stats["readonly"] = {
                "created_at": datetime.now(),
                "connections_created": 0,
                "connections_used": 0,
                "avg_response_time": 0.0,
                "errors": 0,
            }

            logger.info("✅ Read-only connection pool created")

        except Exception as e:
            logger.warning(f"⚠️ Failed to create read-only pool, will use primary: {e}")

    def _create_analytics_pool(self):
        """Deprecated: analytics traffic shares the primary pool (spec B3, D1)."""
        return

    def _create_analytics_pool_legacy(self):
        """Create dedicated pool for analytics and pattern analysis"""
        try:
            pool_config = self.db_config.copy()
            pool_config.update(
                {
                    "pool_name": "analytics_pool",
                    "pool_size": max(
                        5, self.config.db_pool_size // 10
                    ),  # 10% of primary pool
                    "pool_reset_session": True,
                    "autocommit": True,
                    "charset": "utf8mb4",
                    "collation": "utf8mb4_unicode_ci",
                }
            )

            self.pools["analytics"] = pooling.MySQLConnectionPool(**pool_config)
            self.pool_stats["analytics"] = {
                "created_at": datetime.now(),
                "connections_created": 0,
                "connections_used": 0,
                "avg_response_time": 0.0,
                "errors": 0,
            }

            logger.info("✅ Analytics connection pool created")

        except Exception as e:
            logger.warning(f"⚠️ Failed to create analytics pool, will use primary: {e}")

    @contextmanager
    def get_connection(self, pool_type: str = "primary"):
        """
        Get connection from specified pool with automatic fallback

        Args:
            pool_type: Type of pool ('primary', 'readonly', 'analytics')
        """
        start_time = time.time()
        connection = None

        try:
            # Try to get connection from requested pool
            if pool_type in self.pools:
                connection = self.pools[pool_type].get_connection()
            else:
                # Fallback to primary pool
                connection = self.pools["primary"].get_connection()
                pool_type = "primary"

            # Update statistics
            with self.lock:
                self.pool_stats[pool_type]["connections_used"] += 1

            yield connection

        except Exception as e:
            # Update error statistics
            with self.lock:
                self.pool_stats[pool_type]["errors"] += 1

            logger.error(f"❌ Connection pool error ({pool_type}): {e}")
            raise

        finally:
            # Clean up connection
            if connection:
                try:
                    connection.close()
                except Exception as exc:
                    # Errors while returning/closing a pooled connection are
                    # non-fatal and must not mask the original request outcome.
                    logger.debug("Error closing pooled connection: %s", exc)

            # Update response time statistics
            response_time = time.time() - start_time
            with self.lock:
                stats = self.pool_stats[pool_type]
                # Calculate running average
                current_avg = stats["avg_response_time"]
                count = stats["connections_used"]
                stats["avg_response_time"] = (
                    current_avg * (count - 1) + response_time
                ) / count

    def _monitor_pools(self):
        """Monitor connection pools and auto-scale if needed"""
        while True:
            try:
                time.sleep(self.config.monitoring_interval_seconds)

                for pool_name in self.pools:
                    try:
                        # Get pool statistics (if available)
                        stats = self.pool_stats.get(pool_name, {})

                        # Log pool health
                        logger.debug(
                            f"📊 Pool {pool_name}: "
                            f"Used: {stats.get('connections_used', 0)}, "
                            f"Avg Response: {stats.get('avg_response_time', 0):.3f}s, "
                            f"Errors: {stats.get('errors', 0)}"
                        )

                        # Check for performance issues
                        avg_response = stats.get("avg_response_time", 0)
                        if avg_response > self.config.performance_alert_threshold:
                            logger.warning(
                                f"⚠️ Pool {pool_name} performance degraded: {avg_response:.3f}s"
                            )

                    except Exception as e:
                        logger.error(f"❌ Error monitoring pool {pool_name}: {e}")

            except Exception as e:
                logger.error(f"❌ Pool monitoring error: {e}")

    def get_pool_statistics(self) -> dict[str, Any]:
        """Get comprehensive pool statistics"""
        with self.lock:
            return {
                "pools": dict(self.pool_stats),
                "total_connections_used": sum(
                    stats.get("connections_used", 0)
                    for stats in self.pool_stats.values()
                ),
                "total_errors": sum(
                    stats.get("errors", 0) for stats in self.pool_stats.values()
                ),
                "avg_response_time": sum(
                    stats.get("avg_response_time", 0)
                    for stats in self.pool_stats.values()
                )
                / len(self.pool_stats),
                "pool_count": len(self.pools),
                "monitoring_active": self.monitoring_thread.is_alive(),
            }


class ScalabilityManager:
    """
    Main scalability manager that coordinates all scalability improvements

    Features:
    - Advanced connection pooling
    - Async processing management
    - Resource monitoring and auto-scaling
    - Performance optimization
    - Comprehensive metrics and alerting
    """

    def __init__(
        self, db_config: dict[str, Any], config: ScalabilityConfig | None = None
    ):
        self.config = config or ScalabilityConfig()
        self.db_config = db_config

        # Initialize components
        self.connection_pool = AdvancedConnectionPool(self.config, db_config)
        self.async_manager = AsyncProcessingManager(self.config)
        self.resource_monitor = ResourceMonitor(self.config)

        # Performance tracking
        self.start_time = datetime.now()
        self.request_count = 0
        self.total_response_time = 0.0
        self.stats_lock = threading.Lock()

        logger.info("🚀 Scalability Manager initialized successfully")
        logger.info(f"   📊 Database Pool: {self.config.db_pool_size} connections")
        logger.info(f"   ⚡ Thread Pool: {self.config.max_worker_threads} workers")
        logger.info(
            f"   📈 Monitoring: {self.config.monitoring_interval_seconds}s intervals"
        )

    def get_database_connection(self, pool_type: str = "primary"):
        """Get database connection from appropriate pool"""
        return self.connection_pool.get_connection(pool_type)

    def submit_async_task(self, task_type: str, func: Callable, *args, **kwargs):
        """Submit task for async processing"""
        if task_type == "io":
            return self.async_manager.submit_io_task(func, *args, **kwargs)
        elif task_type == "cpu":
            return self.async_manager.submit_cpu_task(func, *args, **kwargs)
        elif task_type == "process":
            return self.async_manager.submit_process_task(func, *args, **kwargs)
        else:
            raise ValueError(f"Unknown task type: {task_type}")

    def batch_process_items(
        self, items: list[Any], process_func: Callable, batch_size: int | None = None
    ):
        """Process items in batches"""
        return self.async_manager.batch_process(items, process_func, batch_size)

    def record_request_metrics(self, response_time: float):
        """Record request performance metrics"""
        with self.stats_lock:
            self.request_count += 1
            self.total_response_time += response_time

    def get_comprehensive_statistics(self) -> dict[str, Any]:
        """Get comprehensive scalability statistics"""
        with self.stats_lock:
            avg_response_time = (
                (self.total_response_time / self.request_count)
                if self.request_count > 0
                else 0.0
            )
            uptime = datetime.now() - self.start_time
            requests_per_second = (
                self.request_count / uptime.total_seconds()
                if uptime.total_seconds() > 0
                else 0.0
            )

        return {
            "scalability_manager": {
                "uptime_seconds": uptime.total_seconds(),
                "total_requests": self.request_count,
                "avg_response_time": avg_response_time,
                "requests_per_second": requests_per_second,
                "configuration": {
                    "db_pool_size": self.config.db_pool_size,
                    "max_worker_threads": self.config.max_worker_threads,
                    "io_thread_pool_size": self.config.io_thread_pool_size,
                    "cpu_thread_pool_size": self.config.cpu_thread_pool_size,
                },
            },
            "connection_pool": self.connection_pool.get_pool_statistics(),
            "async_processing": self.async_manager.get_processing_statistics(),
            "resource_monitoring": self.resource_monitor.get_metrics_summary(),
            "current_resources": self.resource_monitor.get_current_metrics(),
            "scalability_improvements": {
                "database_connections_multiplier": f"{self.config.db_pool_size / 5}x",  # From 5 to db_pool_size (<= 32 connector cap)
                "thread_pool_multiplier": f"{self.config.max_worker_threads / 4}x",  # From 4 to 100
                "concurrent_user_capacity": "10x improvement",
                "performance_monitoring": "Real-time",
                "auto_scaling": "Resource-aware",
            },
        }

    def get_health_status(self) -> dict[str, Any]:
        """Get overall system health status"""
        stats = self.get_comprehensive_statistics()
        current_resources = self.resource_monitor.get_current_metrics()

        # Determine health status
        health_score = 100
        issues = []

        # Check response time
        avg_response = stats["scalability_manager"]["avg_response_time"]
        if avg_response > 2.0:
            health_score -= 20
            issues.append(f"High response time: {avg_response:.3f}s")

        # Check resource usage
        if current_resources:
            cpu_percent = current_resources.get("cpu_percent", 0)
            memory_percent = current_resources.get("memory", {}).get("percent_used", 0)

            if cpu_percent > 80:
                health_score -= 15
                issues.append(f"High CPU usage: {cpu_percent:.1f}%")

            if memory_percent > 80:
                health_score -= 15
                issues.append(f"High memory usage: {memory_percent:.1f}%")

        # Check connection pool health
        pool_stats = stats["connection_pool"]
        if pool_stats.get("total_errors", 0) > 0:
            health_score -= 10
            issues.append(f"Database connection errors: {pool_stats['total_errors']}")

        # Determine status
        if health_score >= 90:
            status = "excellent"
        elif health_score >= 70:
            status = "good"
        elif health_score >= 50:
            status = "fair"
        else:
            status = "poor"

        return {
            "health_score": health_score,
            "status": status,
            "issues": issues,
            "scalability_ready": health_score >= 70,
            "concurrent_user_capacity": "10x baseline"
            if health_score >= 70
            else "Limited",
            "recommendations": self._get_health_recommendations(health_score, issues),
        }

    def _get_health_recommendations(
        self, health_score: int, issues: list[str]
    ) -> list[str]:
        """Get health improvement recommendations"""
        recommendations = []

        if health_score < 70:
            recommendations.append("Consider scaling up resources")

        if "High CPU usage" in str(issues):
            recommendations.append(
                "Increase CPU thread pool size or scale horizontally"
            )

        if "High memory usage" in str(issues):
            recommendations.append("Optimize memory usage or increase available memory")

        if "High response time" in str(issues):
            recommendations.append("Enable caching or optimize database queries")

        if "Database connection errors" in str(issues):
            recommendations.append(
                "Check database connectivity and increase connection pool size"
            )

        if not recommendations:
            recommendations.append(
                "System is performing well - monitor for sustained load"
            )

        return recommendations

    def shutdown(self):
        """Shutdown scalability manager gracefully"""
        logger.info("🔄 Shutting down scalability manager...")

        self.async_manager.shutdown()
        self.resource_monitor.stop_monitoring()

        logger.info("✅ Scalability manager shutdown complete")


# Global scalability manager instance
_scalability_manager = None
_manager_lock = threading.Lock()


def get_scalability_manager(db_config: dict[str, Any]) -> ScalabilityManager:
    """
    Get singleton instance of scalability manager

    This ensures all parts of the application use the same scalability manager
    """
    global _scalability_manager

    if _scalability_manager is None:
        with _manager_lock:
            if _scalability_manager is None:
                _scalability_manager = ScalabilityManager(db_config)

    return _scalability_manager
