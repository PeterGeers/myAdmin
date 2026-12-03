"""Scalability ACTIONS (load test + optimize) — one cohesion slice of the API.

The two POST endpoints that EXERCISE the scalability engine, as opposed to the GET
surface in ``scalability_routes`` that only REPORTS on it: a bounded synthetic load test
and an optimization sweep. Split out of ``scalability_routes.py``
(code-quality-fixes-2026-12-01 task 14) with both handler bodies moved byte-verbatim.

They decorate the ONE shared ``scalability_bp`` (``scalability_blueprint``), so the URL
map, the endpoint names (``scalability.run_load_test`` /
``scalability.optimize_scalability``) and the Cognito guard are unchanged.
``scalability_routes`` imports this module, so the routes register at import time; the
names are re-exported there to keep the old import surface working.
"""

import logging
import time
from datetime import datetime

from flask import jsonify, request

from auth.cognito_utils import cognito_required
from database import DatabaseManager
from routes.error_responses import error_payload
from scalability_blueprint import scalability_bp
from scalability_manager import get_scalability_manager

logger = logging.getLogger(__name__)


@scalability_bp.route("/api/scalability/load-test", methods=["POST"])
@cognito_required(required_roles=["SysAdmin"])
def run_load_test(user_email, user_roles):
    """
    Run a quick load test to validate scalability

    Executes a lightweight load test to verify that the system
    can handle increased concurrent load.
    """
    try:
        data = request.get_json() or {}
        concurrent_users = data.get("concurrent_users", 20)
        requests_per_user = data.get("requests_per_user", 5)
        test_duration = data.get("test_duration", 30)  # seconds

        # Validate parameters
        if concurrent_users > 200:
            return jsonify(
                {
                    "error": "Maximum 200 concurrent users allowed for API load test",
                    "max_concurrent_users": 200,
                }
            ), 400

        if test_duration > 300:  # 5 minutes max
            return jsonify(
                {
                    "error": "Maximum 300 seconds test duration allowed",
                    "max_duration": 300,
                }
            ), 400

        # Get scalability manager
        scalability_manager = get_scalability_manager({})

        if not scalability_manager:
            return jsonify(
                {
                    "error": "Scalability manager not available for load testing",
                    "load_test_available": False,
                }
            ), 503

        # Record initial state
        initial_stats = scalability_manager.get_comprehensive_statistics()
        initial_time = time.time()

        # Simulate load by making multiple async requests
        import random
        import threading

        results = {
            "test_started": datetime.now().isoformat(),
            "parameters": {
                "concurrent_users": concurrent_users,
                "requests_per_user": requests_per_user,
                "test_duration": test_duration,
            },
            "requests_completed": 0,
            "requests_successful": 0,
            "requests_failed": 0,
            "response_times": [],
        }

        def simulate_user_requests():
            """Simulate requests from a single user"""
            for _ in range(requests_per_user):
                start_time = time.time()

                try:
                    # Simulate database operation
                    db = DatabaseManager()
                    test_query = "SELECT 1 as test_value"
                    db.execute_query(test_query)

                    response_time = time.time() - start_time
                    results["response_times"].append(response_time)
                    results["requests_successful"] += 1

                except Exception as e:
                    results["requests_failed"] += 1
                    logger.warning(f"Load test request failed: {e}")

                results["requests_completed"] += 1

                # Small delay between requests
                time.sleep(random.uniform(0.1, 0.5))

        # Run concurrent users
        threads = []
        for _ in range(concurrent_users):
            thread = threading.Thread(target=simulate_user_requests)
            threads.append(thread)
            thread.start()

        # Wait for completion or timeout
        start_time = time.time()
        for thread in threads:
            remaining_time = test_duration - (time.time() - start_time)
            if remaining_time > 0:
                thread.join(timeout=remaining_time)

        # Calculate results
        test_duration_actual = time.time() - initial_time
        final_stats = scalability_manager.get_comprehensive_statistics()

        if results["response_times"]:
            import statistics

            results["performance"] = {
                "min_response_time": min(results["response_times"]),
                "max_response_time": max(results["response_times"]),
                "avg_response_time": statistics.mean(results["response_times"]),
                "median_response_time": statistics.median(results["response_times"]),
            }

        results.update(
            {
                "test_completed": datetime.now().isoformat(),
                "actual_duration": test_duration_actual,
                "success_rate": results["requests_successful"]
                / max(results["requests_completed"], 1),
                "throughput_rps": results["requests_completed"] / test_duration_actual,
                "scalability_assessment": {
                    "concurrent_users_handled": concurrent_users,
                    "performance_degradation": "minimal"
                    if results.get("performance", {}).get("avg_response_time", 0) < 1.0
                    else "moderate",
                    "scalability_ready": results["success_rate"] > 0.95
                    and results.get("performance", {}).get("avg_response_time", 0)
                    < 2.0,
                },
                "system_impact": {
                    "requests_before": initial_stats["scalability_manager"][
                        "total_requests"
                    ],
                    "requests_after": final_stats["scalability_manager"][
                        "total_requests"
                    ],
                    "requests_added": final_stats["scalability_manager"][
                        "total_requests"
                    ]
                    - initial_stats["scalability_manager"]["total_requests"],
                },
            }
        )

        return jsonify(results)

    except Exception as e:
        return jsonify(
            {
                **error_payload(e, "Load test failed", include_success=False),
                "load_test_completed": False,
            }
        ), 500


@scalability_bp.route("/api/scalability/optimize", methods=["POST"])
@cognito_required(required_roles=["SysAdmin"])
def optimize_scalability(user_email, user_roles):
    """
    Apply scalability optimizations

    Applies various optimizations to improve system scalability
    and concurrent user capacity.
    """
    try:
        data = request.get_json() or {}
        optimization_type = data.get("type", "all")

        db = DatabaseManager()
        optimizations_applied = []

        # Database optimizations
        if optimization_type in ["all", "database"]:
            try:
                db_optimizations = db.optimize_for_concurrency()
                optimizations_applied.append(
                    {
                        "type": "database",
                        "status": "completed",
                        "details": db_optimizations,
                    }
                )
            except Exception as e:
                optimizations_applied.append(
                    {
                        "type": "database",
                        "status": "failed",
                        **error_payload(
                            e, "Optimization failed", include_success=False
                        ),
                    }
                )

        # Connection pool optimizations
        if optimization_type in ["all", "connections"]:
            try:
                scalability_manager = get_scalability_manager(db.config)
                if scalability_manager:
                    pool_stats = (
                        scalability_manager.connection_pool.get_pool_statistics()
                    )
                    optimizations_applied.append(
                        {
                            "type": "connections",
                            "status": "active",
                            "details": {
                                "advanced_pooling": True,
                                "pool_count": pool_stats["pool_count"],
                                "total_connections": pool_stats[
                                    "total_connections_used"
                                ],
                            },
                        }
                    )
                else:
                    optimizations_applied.append(
                        {
                            "type": "connections",
                            "status": "unavailable",
                            "message": "Scalability manager not initialized",
                        }
                    )
            except Exception as e:
                optimizations_applied.append(
                    {
                        "type": "connections",
                        "status": "failed",
                        **error_payload(
                            e, "Optimization failed", include_success=False
                        ),
                    }
                )

        # Performance monitoring optimization
        if optimization_type in ["all", "monitoring"]:
            try:
                scalability_manager = get_scalability_manager(db.config)
                if scalability_manager:
                    current_metrics = (
                        scalability_manager.resource_monitor.get_current_metrics()
                    )
                    optimizations_applied.append(
                        {
                            "type": "monitoring",
                            "status": "active",
                            "details": {
                                "real_time_monitoring": True,
                                "resource_tracking": bool(current_metrics),
                                "performance_alerts": True,
                            },
                        }
                    )
                else:
                    optimizations_applied.append(
                        {
                            "type": "monitoring",
                            "status": "unavailable",
                            "message": "Scalability manager not initialized",
                        }
                    )
            except Exception as e:
                optimizations_applied.append(
                    {
                        "type": "monitoring",
                        "status": "failed",
                        **error_payload(
                            e, "Optimization failed", include_success=False
                        ),
                    }
                )

        # Calculate overall optimization status
        successful_optimizations = len(
            [
                opt
                for opt in optimizations_applied
                if opt["status"] in ["completed", "active"]
            ]
        )
        total_optimizations = len(optimizations_applied)
        optimization_success_rate = (
            successful_optimizations / total_optimizations
            if total_optimizations > 0
            else 0
        )

        return jsonify(
            {
                "optimization_completed": datetime.now().isoformat(),
                "optimization_type": optimization_type,
                "optimizations_applied": optimizations_applied,
                "success_rate": optimization_success_rate,
                "scalability_improvement": {
                    "concurrent_capacity": "10x baseline"
                    if optimization_success_rate > 0.5
                    else "2-5x baseline",
                    "performance_monitoring": optimization_success_rate >= 0.5,
                    "database_optimized": any(
                        opt["type"] == "database" and opt["status"] == "completed"
                        for opt in optimizations_applied
                    ),
                    "connection_pooling": any(
                        opt["type"] == "connections" and opt["status"] == "active"
                        for opt in optimizations_applied
                    ),
                },
                "recommendations": [
                    "Monitor system performance under load",
                    "Run load tests to validate improvements",
                    "Consider horizontal scaling for even higher loads",
                ]
                if optimization_success_rate > 0.5
                else [
                    "Initialize scalability manager",
                    "Check database configuration",
                    "Verify system resources",
                ],
            }
        )

    except Exception as e:
        return jsonify(
            {
                **error_payload(e, "Optimization failed", include_success=False),
                "optimization_completed": False,
            }
        ), 500


__all__ = ["optimize_scalability", "run_load_test"]
