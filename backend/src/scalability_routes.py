"""Scalability MONITORING routes (facade): the GET surface + the manager handle.

Provides the monitoring/reporting half of the scalability API — dashboard, realtime
metrics, config, alerts, status, database status, performance. The two POST endpoints
that EXERCISE the engine (``/load-test`` and ``/optimize``) live in
``scalability_action_routes.py``; both slices decorate the ONE shared ``scalability_bp``
(``scalability_blueprint.py``), so ``app.py`` keeps its single ``register_blueprint``
call, the URL map is unchanged and every endpoint name stays ``scalability.<view>``.

``scalability_manager`` / ``set_scalability_manager`` stay HERE because the
status/performance handlers read that module global and ``app.py`` wires it by importing
``set_scalability_manager`` from this module.

Requirements addressed:
- REQ-PAT-006: Scalability - System supports 10x more concurrent users without performance degradation
"""

import logging
from datetime import datetime

from flask import jsonify

from auth.cognito_utils import cognito_required
from database import DatabaseManager
from routes.error_responses import error_payload
from scalability_action_routes import (  # noqa: F401  (registers the 2 POST routes)
    optimize_scalability,
    run_load_test,
)
from scalability_blueprint import scalability_bp
from scalability_manager import get_scalability_manager

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@scalability_bp.route("/api/scalability/dashboard", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def scalability_dashboard(user_email, user_roles):
    """
    Get comprehensive scalability dashboard data

    Returns real-time metrics, health status, and performance statistics
    for monitoring 10x concurrent user capacity.
    """
    try:
        # Get database manager (environment selected by APP_ENV)
        db = DatabaseManager()

        # Get scalability manager
        scalability_manager = None
        try:
            scalability_manager = get_scalability_manager(db.config)
        except Exception as e:
            logger.warning(f"Scalability manager not available: {e}")

        dashboard_data = {
            "timestamp": datetime.now().isoformat(),
            "scalability_active": scalability_manager is not None,
            "concurrent_capacity": "10x baseline"
            if scalability_manager
            else "1x baseline",
        }

        if scalability_manager:
            # Get comprehensive statistics
            stats = scalability_manager.get_comprehensive_statistics()
            health = scalability_manager.get_health_status()

            dashboard_data.update(
                {
                    "health_status": health,
                    "performance_metrics": {
                        "uptime_seconds": stats["scalability_manager"][
                            "uptime_seconds"
                        ],
                        "total_requests": stats["scalability_manager"][
                            "total_requests"
                        ],
                        "avg_response_time": stats["scalability_manager"][
                            "avg_response_time"
                        ],
                        "requests_per_second": stats["scalability_manager"][
                            "requests_per_second"
                        ],
                    },
                    "connection_pools": {
                        "total_connections_used": stats["connection_pool"][
                            "total_connections_used"
                        ],
                        "total_errors": stats["connection_pool"]["total_errors"],
                        "avg_response_time": stats["connection_pool"][
                            "avg_response_time"
                        ],
                        "pool_count": stats["connection_pool"]["pool_count"],
                    },
                    "async_processing": {
                        "io_tasks_processed": stats["async_processing"][
                            "tasks_processed"
                        ]["io_tasks"],
                        "cpu_tasks_processed": stats["async_processing"][
                            "tasks_processed"
                        ]["cpu_tasks"],
                        "batch_operations": stats["async_processing"][
                            "tasks_processed"
                        ]["batch_operations"],
                        "avg_processing_time": stats["async_processing"]["performance"][
                            "avg_processing_time"
                        ],
                    },
                    "resource_monitoring": stats.get("resource_monitoring", {}),
                    "current_resources": stats.get("current_resources", {}),
                    "scalability_improvements": stats["scalability_improvements"],
                }
            )
        else:
            # Fallback data when scalability manager is not available
            dashboard_data.update(
                {
                    "health_status": {
                        "health_score": 50,
                        "status": "limited",
                        "scalability_ready": False,
                        "issues": ["Scalability manager not initialized"],
                    },
                    "performance_metrics": {
                        "message": "Limited performance monitoring available"
                    },
                    "recommendations": [
                        "Initialize scalability manager for 10x improvement",
                        "Enable advanced connection pooling",
                        "Configure async processing",
                    ],
                }
            )

        # Get database-specific scalability info
        try:
            db_stats = db.get_scalability_statistics()
            db_health = db.get_scalability_health()
            pool_status = db.get_connection_pool_status()

            dashboard_data["database_scalability"] = {
                "statistics": db_stats,
                "health": db_health,
                "connection_pools": pool_status,
            }
        except Exception as e:
            dashboard_data["database_scalability"] = error_payload(
                e, "Database scalability info unavailable", include_success=False
            )

        return jsonify(dashboard_data)

    except Exception as e:
        return jsonify(
            {
                **error_payload(
                    e, "Scalability dashboard unavailable", include_success=False
                ),
                "scalability_active": False,
                "concurrent_capacity": "Unknown",
            }
        ), 500


@scalability_bp.route("/api/scalability/metrics/realtime", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def realtime_metrics(user_email, user_roles):
    """
    Get real-time performance metrics

    Returns current system performance metrics including CPU, memory,
    response times, and throughput for monitoring scalability.
    """
    try:
        scalability_manager = get_scalability_manager({})

        if not scalability_manager:
            return jsonify(
                {
                    "error": "Scalability manager not available",
                    "realtime_monitoring": False,
                }
            ), 503

        # Get current metrics
        current_metrics = scalability_manager.resource_monitor.get_current_metrics()

        # Get recent performance data
        stats = scalability_manager.get_comprehensive_statistics()

        realtime_data = {
            "timestamp": datetime.now().isoformat(),
            "realtime_monitoring": True,
            "current_performance": {
                "response_time": stats["scalability_manager"]["avg_response_time"],
                "requests_per_second": stats["scalability_manager"][
                    "requests_per_second"
                ],
                "total_requests": stats["scalability_manager"]["total_requests"],
                "uptime_seconds": stats["scalability_manager"]["uptime_seconds"],
            },
            "system_resources": current_metrics,
            "connection_pools": {
                "active_connections": stats["connection_pool"][
                    "total_connections_used"
                ],
                "pool_errors": stats["connection_pool"]["total_errors"],
                "pool_response_time": stats["connection_pool"]["avg_response_time"],
            },
            "async_processing": {
                "queue_sizes": stats["async_processing"]["performance"]["queue_sizes"],
                "processing_time": stats["async_processing"]["performance"][
                    "avg_processing_time"
                ],
            },
        }

        return jsonify(realtime_data)

    except Exception as e:
        return jsonify(
            {
                **error_payload(
                    e, "Realtime metrics unavailable", include_success=False
                ),
                "realtime_monitoring": False,
            }
        ), 500


@scalability_bp.route("/api/scalability/config", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def get_scalability_config(user_email, user_roles):
    """
    Get current scalability configuration

    Returns the current scalability settings and configuration
    for monitoring and tuning purposes.
    """
    try:
        scalability_manager = get_scalability_manager({})

        if not scalability_manager:
            return jsonify(
                {
                    "scalability_configured": False,
                    "message": "Scalability manager not initialized",
                    "default_config": {
                        "db_pool_size": 5,
                        "max_worker_threads": 4,
                        "concurrent_capacity": "1x baseline",
                    },
                }
            )

        config = scalability_manager.config
        stats = scalability_manager.get_comprehensive_statistics()

        return jsonify(
            {
                "scalability_configured": True,
                "configuration": {
                    "database": {
                        "pool_size": config.db_pool_size,
                        "max_overflow": config.db_max_overflow,
                        "pool_timeout": config.db_pool_timeout,
                        "pool_recycle": config.db_pool_recycle,
                    },
                    "threading": {
                        "max_worker_threads": config.max_worker_threads,
                        "io_thread_pool_size": config.io_thread_pool_size,
                        "cpu_thread_pool_size": config.cpu_thread_pool_size,
                    },
                    "async_processing": {
                        "queue_size": config.async_queue_size,
                        "batch_processing_size": config.batch_processing_size,
                    },
                    "monitoring": {
                        "monitoring_interval_seconds": config.monitoring_interval_seconds,
                        "performance_alert_threshold": config.performance_alert_threshold,
                        "resource_alert_threshold": config.resource_alert_threshold,
                    },
                },
                "current_performance": {
                    "uptime_seconds": stats["scalability_manager"]["uptime_seconds"],
                    "total_requests": stats["scalability_manager"]["total_requests"],
                    "avg_response_time": stats["scalability_manager"][
                        "avg_response_time"
                    ],
                    "requests_per_second": stats["scalability_manager"][
                        "requests_per_second"
                    ],
                },
                "scalability_improvements": stats["scalability_improvements"],
                "concurrent_capacity": "10x baseline",
            }
        )

    except Exception as e:
        return jsonify(
            {
                **error_payload(
                    e, "Scalability configuration unavailable", include_success=False
                ),
                "scalability_configured": False,
            }
        ), 500


@scalability_bp.route("/api/scalability/alerts", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def get_scalability_alerts(user_email, user_roles):
    """
    Get current scalability alerts and warnings

    Returns any active alerts related to performance, resource usage,
    or scalability issues.
    """
    try:
        scalability_manager = get_scalability_manager({})

        if not scalability_manager:
            return jsonify(
                {
                    "alerts_available": False,
                    "message": "Scalability manager not initialized",
                    "alerts": [],
                }
            )

        # Get health status (includes issues)
        health = scalability_manager.get_health_status()

        # Get resource monitoring alerts
        metrics_summary = scalability_manager.resource_monitor.get_metrics_summary()

        alerts = []

        # Health-based alerts
        if health["health_score"] < 70:
            alerts.append(
                {
                    "type": "performance",
                    "severity": "warning"
                    if health["health_score"] >= 50
                    else "critical",
                    "message": f"System health score is {health['health_score']} (below optimal)",
                    "timestamp": datetime.now().isoformat(),
                    "recommendations": health.get("recommendations", []),
                }
            )

        # Add specific issues as alerts
        for issue in health.get("issues", []):
            severity = "critical" if "error" in issue.lower() else "warning"
            alerts.append(
                {
                    "type": "system",
                    "severity": severity,
                    "message": issue,
                    "timestamp": datetime.now().isoformat(),
                }
            )

        # Resource-based alerts
        if "alerts" in metrics_summary:
            recent_alerts = metrics_summary["alerts"].get("recent_alerts", [])
            for alert in recent_alerts:
                alerts.append(
                    {
                        "type": alert.get("type", "resource"),
                        "severity": alert.get("severity", "info"),
                        "message": alert.get("message", "Resource alert"),
                        "timestamp": alert.get("timestamp", datetime.now().isoformat()),
                    }
                )

        # Sort alerts by severity and timestamp
        severity_order = {"critical": 0, "warning": 1, "info": 2}
        alerts.sort(
            key=lambda x: (severity_order.get(x["severity"], 3), x["timestamp"]),
            reverse=True,
        )

        return jsonify(
            {
                "alerts_available": True,
                "alert_count": len(alerts),
                "alerts": alerts,
                "system_health": {
                    "score": health["health_score"],
                    "status": health["status"],
                    "scalability_ready": health["scalability_ready"],
                },
            }
        )

    except Exception as e:
        return jsonify(
            {
                **error_payload(
                    e, "Scalability alerts unavailable", include_success=False
                ),
                "alerts_available": False,
            }
        ), 500


# Global variables set by app.py
scalability_manager = None


def set_scalability_manager(manager):
    """Set scalability manager instance"""
    global scalability_manager
    scalability_manager = manager


@scalability_bp.route("/api/scalability/status", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def scalability_status(user_email, user_roles):
    """Get comprehensive scalability status"""
    if not scalability_manager:
        return jsonify(
            {
                "scalability_active": False,
                "message": "Scalability manager not initialized",
                "concurrent_capacity": "1x baseline",
            }
        ), 503

    try:
        stats = scalability_manager.get_comprehensive_statistics()
        health = scalability_manager.get_health_status()

        return jsonify(
            {
                "scalability_active": True,
                "health": health,
                "statistics": stats,
                "concurrent_capacity": "10x baseline",
                "performance_ready": health["scalability_ready"],
            }
        )

    except Exception as e:
        return jsonify(
            {
                "scalability_active": False,
                **error_payload(
                    e, "Scalability status unavailable", include_success=False
                ),
                "concurrent_capacity": "Unknown",
            }
        ), 500


@scalability_bp.route("/api/scalability/database", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def scalability_database_status(user_email, user_roles):
    """Get database scalability status"""
    try:
        db = DatabaseManager()

        scalability_stats = db.get_scalability_statistics()
        health_status = db.get_scalability_health()
        pool_status = db.get_connection_pool_status()
        optimization_info = db.optimize_for_concurrency()

        return jsonify(
            {
                "database_scalability": {
                    "statistics": scalability_stats,
                    "health": health_status,
                    "connection_pools": pool_status,
                    "optimization_recommendations": optimization_info,
                }
            }
        )

    except Exception as e:
        return jsonify(
            {
                **error_payload(
                    e, "Database scalability unavailable", include_success=False
                ),
                "database_scalability": "unavailable",
            }
        ), 500


@scalability_bp.route("/api/scalability/performance", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def scalability_performance(user_email, user_roles):
    """Get real-time performance metrics"""
    if not scalability_manager:
        return jsonify(
            {
                "performance_monitoring": False,
                "message": "Scalability manager not initialized",
            }
        ), 503

    try:
        current_metrics = scalability_manager.resource_monitor.get_current_metrics()
        metrics_summary = scalability_manager.resource_monitor.get_metrics_summary()

        return jsonify(
            {
                "performance_monitoring": True,
                "current_metrics": current_metrics,
                "metrics_summary": metrics_summary,
                "monitoring_interval": scalability_manager.config.monitoring_interval_seconds,
            }
        )

    except Exception as e:
        return jsonify(
            {
                "performance_monitoring": False,
                **error_payload(
                    e, "Performance monitoring unavailable", include_success=False
                ),
            }
        ), 500
