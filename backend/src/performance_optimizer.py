import gc
import os
import time
import tracemalloc
from datetime import datetime
from typing import Any

import psutil
from flask import request

from database_migrations import QueryOptimizer


class PerformanceProfiler:
    """Performance profiling and optimization utilities"""

    def __init__(self) -> None:
        self.query_optimizer = QueryOptimizer()
        self.performance_logs = []
        self.memory_snapshots = []

    def _calculate_memory_diff(
        self, snapshot_before: Any, snapshot_after: Any
    ) -> dict[str, Any]:
        """Calculate memory difference between snapshots"""
        top_stats = snapshot_after.compare_to(snapshot_before, "lineno")

        total_memory_diff = 0
        memory_details = []

        for stat in top_stats[:10]:  # Top 10 memory changes
            memory_diff = stat.size_diff
            total_memory_diff += memory_diff
            memory_details.append(
                {
                    "filename": stat.traceback[0].filename,
                    "lineno": stat.traceback[0].lineno,
                    "size_diff": memory_diff,
                    "block_count_diff": stat.count_diff,
                }
            )

        return {
            "total_diff_bytes": total_memory_diff,
            "total_diff_mb": total_memory_diff / (1024 * 1024),
            "details": memory_details,
        }

    def _log_performance(
        self,
        function_name: str,
        execution_time: float,
        memory_diff: dict[str, Any] | None,
        args: tuple,
        kwargs: dict,
        error: str | None = None,
    ) -> None:
        """Log performance metrics"""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "function": function_name,
            "execution_time_seconds": execution_time,
            "memory_diff": memory_diff,
            "args": str(args),
            "kwargs": str(kwargs),
            "error": error,
        }

        self.performance_logs.append(log_entry)

        # Print summary
        print(f"Performance: {function_name} - {execution_time:.4f}s")
        if memory_diff:
            print(f"Memory: {memory_diff['total_diff_mb']:.2f} MB change")

    def get_performance_report(self) -> dict[str, Any]:
        """Generate performance report"""
        if not self.performance_logs:
            return {"message": "No performance data available"}

        # Calculate statistics
        total_time = sum(log["execution_time_seconds"] for log in self.performance_logs)
        avg_time = total_time / len(self.performance_logs)
        max_time = max(log["execution_time_seconds"] for log in self.performance_logs)
        min_time = min(log["execution_time_seconds"] for log in self.performance_logs)

        # Group by function
        function_stats = {}
        for log in self.performance_logs:
            func_name = log["function"]
            if func_name not in function_stats:
                function_stats[func_name] = {"count": 0, "total_time": 0, "errors": 0}
            function_stats[func_name]["count"] += 1
            function_stats[func_name]["total_time"] += log["execution_time_seconds"]
            if log["error"]:
                function_stats[func_name]["errors"] += 1

        return {
            "summary": {
                "total_calls": len(self.performance_logs),
                "total_time_seconds": total_time,
                "average_time_seconds": avg_time,
                "max_time_seconds": max_time,
                "min_time_seconds": min_time,
            },
            "by_function": function_stats,
            "logs": self.performance_logs[-50:],  # Last 50 logs
        }

    def detect_n_plus_1_queries(
        self, db_manager: Any, query_patterns: list[dict]
    ) -> dict[str, Any]:
        """Detect potential N+1 query patterns"""
        n_plus_1_report = {
            "potential_issues": [],
            "analysis_date": datetime.now().isoformat(),
        }

        for pattern in query_patterns:
            # Analyze the query pattern
            analysis = self.query_optimizer.analyze_query(pattern["query"])

            # Check for N+1 patterns
            if self._is_potential_n_plus_1(analysis):
                n_plus_1_report["potential_issues"].append(
                    {
                        "query_pattern": pattern["name"],
                        "query": pattern["query"],
                        "analysis": analysis,
                        "recommendation": self._get_n_plus_1_fix_recommendation(
                            pattern
                        ),
                    }
                )

        return n_plus_1_report

    def _is_potential_n_plus_1(self, analysis: dict[str, Any]) -> bool:
        """Check if query analysis suggests N+1 pattern"""
        if not analysis.get("explain_result"):
            return False

        for row in analysis["explain_result"]:
            # Look for queries that scan many rows without proper joins
            if (
                row.get("rows")
                and row["rows"] > 100
                and row.get("type") not in ["eq_ref", "const"]
            ):
                return True

        return False

    def _get_n_plus_1_fix_recommendation(self, query_pattern: dict) -> list[str]:
        """Get recommendation for fixing N+1 query"""
        recommendations = []

        # Common N+1 patterns and fixes
        if "WHERE id IN" in query_pattern["query"].upper():
            recommendations.append(
                "Consider using JOIN instead of multiple queries with IN clauses"
            )

        if (
            "SELECT * FROM" in query_pattern["query"].upper()
            and "WHERE" in query_pattern["query"].upper()
        ):
            recommendations.append(
                "Use JOIN to fetch related data in a single query instead of multiple queries"
            )

        recommendations.append(
            "Implement batch loading with proper JOINs to reduce query count"
        )

        return recommendations

    def optimize_batch_processing(
        self, items: list, batch_size: int = 100, process_func: Any = None
    ) -> dict[str, Any]:
        """Optimize batch processing with proper batching"""
        if not process_func:
            raise ValueError("process_func must be provided")

        start_time = time.time()
        total_items = len(items)
        processed_items = 0
        results = []

        # Process in batches
        for i in range(0, total_items, batch_size):
            batch = items[i : i + batch_size]
            batch_results = process_func(batch)
            results.extend(batch_results)
            processed_items += len(batch)

            # Progress reporting
            progress = (processed_items / total_items) * 100
            print(
                f"Batch processing: {progress:.1f}% complete ({processed_items}/{total_items})"
            )

        end_time = time.time()
        processing_time = end_time - start_time

        return {
            "results": results,
            "total_items": total_items,
            "processing_time_seconds": processing_time,
            "items_per_second": total_items / processing_time
            if processing_time > 0
            else 0,
        }

    def check_memory_leaks(self) -> dict[str, Any]:
        """Check for memory leaks by taking snapshots"""
        # Take initial snapshot
        tracemalloc.start()
        snapshot1 = tracemalloc.take_snapshot()

        # Force garbage collection
        gc.collect()

        # Take second snapshot
        snapshot2 = tracemalloc.take_snapshot()
        tracemalloc.stop()

        # Compare snapshots
        top_stats = snapshot2.compare_to(snapshot1, "lineno")

        memory_leak_report = {
            "timestamp": datetime.now().isoformat(),
            "potential_leaks": [],
            "memory_usage_summary": self._get_memory_summary(),
        }

        # Analyze top memory differences
        for stat in top_stats[:20]:  # Top 20 potential leaks
            if stat.size_diff > 100000:  # More than 100KB difference
                memory_leak_report["potential_leaks"].append(
                    {
                        "filename": stat.traceback[0].filename,
                        "lineno": stat.traceback[0].lineno,
                        "size_diff_bytes": stat.size_diff,
                        "size_diff_mb": stat.size_diff / (1024 * 1024),
                        "block_count_diff": stat.count_diff,
                        "traceback": self._format_traceback(stat.traceback),
                    }
                )

        return memory_leak_report

    def _get_memory_summary(self) -> dict[str, Any]:
        """Get current memory usage summary"""
        process = psutil.Process(os.getpid())
        return {
            "rss_mb": process.memory_info().rss / (1024 * 1024),
            "vms_mb": process.memory_info().vms / (1024 * 1024),
            "percent": process.memory_percent(),
        }

    def _format_traceback(self, traceback: Any) -> str:
        """Format traceback for reporting"""
        return "\n".join(
            [f"  File: {frame.filename}:{frame.lineno}" for frame in traceback]
        )

    def implement_caching_strategies(self, cache_config: dict) -> dict[str, Any]:
        """Implement various caching strategies"""
        caching_strategies = {
            "query_caching": cache_config.get("query_caching", True),
            "result_caching": cache_config.get("result_caching", True),
            "ttl_seconds": cache_config.get("ttl_seconds", 300),
        }

        # Configure query optimizer caching
        if caching_strategies["query_caching"]:
            self.query_optimizer.cache_ttl = caching_strategies["ttl_seconds"]

        return {
            "status": "Caching strategies implemented",
            "config": caching_strategies,
            "query_cache_ttl": self.query_optimizer.cache_ttl,
        }

    def analyze_performance_bottlenecks(self, performance_data: dict) -> dict[str, Any]:
        """Analyze performance data for bottlenecks"""
        if not performance_data or not performance_data.get("logs"):
            return {"message": "No performance data to analyze"}

        bottlenecks = []
        slow_threshold = 1.0  # 1 second threshold for "slow" queries

        for log in performance_data["logs"]:
            if log["execution_time_seconds"] > slow_threshold:
                bottleneck = {
                    "function": log["function"],
                    "execution_time": log["execution_time_seconds"],
                    "memory_usage": log.get("memory_diff", {}).get("total_diff_mb", 0),
                    "args": log["args"],
                    "recommendations": [],
                }

                # Add recommendations based on function name
                if "query" in log["function"].lower():
                    bottleneck["recommendations"].append(
                        "Consider adding database indexes for this query"
                    )
                    bottleneck["recommendations"].append(
                        "Review query structure for optimization opportunities"
                    )

                if (
                    "process" in log["function"].lower()
                    or "parse" in log["function"].lower()
                ):
                    bottleneck["recommendations"].append(
                        "Check for inefficient loops or algorithms"
                    )
                    bottleneck["recommendations"].append(
                        "Consider batch processing for large datasets"
                    )

                bottlenecks.append(bottleneck)

        return {
            "bottlenecks_found": len(bottlenecks),
            "slow_threshold_seconds": slow_threshold,
            "bottlenecks": bottlenecks,
            "analysis_date": datetime.now().isoformat(),
        }


# Performance monitoring middleware
def performance_middleware(app: Any) -> PerformanceProfiler:
    """Add performance monitoring to Flask app"""
    profiler = PerformanceProfiler()

    @app.before_request
    def start_performance_monitoring() -> None:
        # Start timing
        request.start_time = time.time()

        # Start memory tracking for API requests
        if request.path.startswith("/api/"):
            tracemalloc.start()

    @app.after_request
    def log_performance(response: Any) -> Any:
        # Calculate execution time
        if hasattr(request, "start_time"):
            execution_time = time.time() - request.start_time
            response.headers["X-Execution-Time"] = f"{execution_time:.4f}s"

        # Log memory usage for API requests
        if request.path.startswith("/api/") and hasattr(
            tracemalloc, "get_traced_memory"
        ):
            current, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            response.headers["X-Memory-Usage"] = f"{current / 1024:.2f} KB"
            response.headers["X-Memory-Peak"] = f"{peak / 1024:.2f} KB"

        return response

    # Add profiler to app context
    app.perf_profiler = profiler

    return profiler


# Memory management utilities
class MemoryManager:
    """Memory management and reporting"""

    def get_memory_usage_report(self) -> dict[str, Any]:
        """Get current memory usage report"""
        try:
            import psutil

            process = psutil.Process(os.getpid())
            mem_info = process.memory_info()

            return {
                "timestamp": datetime.now().isoformat(),
                "process_id": os.getpid(),
                "rss_mb": mem_info.rss / (1024 * 1024),
                "vms_mb": mem_info.vms / (1024 * 1024),
                "percent": process.memory_percent(),
                "threads": process.num_threads(),
                "open_files": len(process.open_files())
                if hasattr(process, "open_files")
                else "N/A",
                "connections": len(process.connections())
                if hasattr(process, "connections")
                else "N/A",
            }

        except ImportError:
            return {
                "error": "psutil not available for detailed memory monitoring",
                "timestamp": datetime.now().isoformat(),
            }


# Performance optimization API endpoints
def register_performance_endpoints(app: Any) -> None:
    """Register performance monitoring and optimization endpoints.

    S2 T6 (R1.1): every performance/diagnostic endpoint is SysAdmin-only and
    verified-JWT protected — these expose system internals (memory, profiling,
    N+1 analysis) and must not be reachable anonymously.
    """
    from auth.cognito_utils import cognito_required

    profiler = PerformanceProfiler()
    memory_manager = MemoryManager()

    @app.route("/api/performance/status", methods=["GET"])
    @cognito_required(required_roles=["SysAdmin"])
    def performance_status(user_email: str, user_roles: list[str]) -> dict[str, Any]:
        """Get current performance status"""
        report = profiler.get_performance_report()
        memory_report = memory_manager.get_memory_usage_report()

        return {
            "success": True,
            "performance": report,
            "memory": memory_report,
            "timestamp": datetime.now().isoformat(),
        }

    @app.route("/api/performance/analyze", methods=["POST"])
    @cognito_required(required_roles=["SysAdmin"])
    def analyze_performance(user_email: str, user_roles: list[str]) -> dict[str, Any]:
        """Analyze performance data"""
        data = request.get_json()
        analysis = profiler.analyze_performance_bottlenecks(data)

        return {"success": True, "analysis": analysis}

    @app.route("/api/performance/memory-check", methods=["GET"])
    @cognito_required(required_roles=["SysAdmin"])
    def memory_check(user_email: str, user_roles: list[str]) -> dict[str, Any]:
        """Check for memory leaks"""
        leak_report = profiler.check_memory_leaks()

        return {"success": True, "memory_report": leak_report}

    @app.route("/api/performance/optimize", methods=["POST"])
    @cognito_required(required_roles=["SysAdmin"])
    def optimize_performance(user_email: str, user_roles: list[str]) -> dict[str, Any]:
        """Run performance optimization"""
        data = request.get_json()
        cache_config = data.get("caching", {})

        # Implement caching strategies
        caching_result = profiler.implement_caching_strategies(cache_config)

        # Check for N+1 queries
        query_patterns = data.get("query_patterns", [])
        n_plus_1_report = profiler.detect_n_plus_1_queries(app.db, query_patterns)

        return {
            "success": True,
            "caching": caching_result,
            "n_plus_1_analysis": n_plus_1_report,
            "recommendations": _get_performance_recommendations(),
        }

    def _get_performance_recommendations() -> list[str]:
        """Get general performance recommendations"""
        return [
            "Implement query caching for frequent database queries",
            "Use batch processing for large datasets",
            "Optimize database indexes for common query patterns",
            "Monitor memory usage regularly to detect leaks",
            "Profile critical functions to identify bottlenecks",
            "Consider using connection pooling for database connections",
            "Implement proper pagination for API endpoints",
            "Use asynchronous processing for I/O-bound operations",
        ]
