"""
System Health Routes Blueprint

Handles health check, status, and monitoring endpoints.
Extracted from app.py during refactoring (Phase 1.2)

Environment/database diagnostics report the RESOLVED target from the
Environment_Resolver (``APP_ENV`` -> schema always ``finance``; TEST vs PRODUCTION
from the resolved MySQL target label), never the retired ``TEST_MODE`` /
``TEST_DB_NAME`` / ``testfinance`` switch. See the test-environment spec Phase 6
env-var audit finding #1.
"""

import logging
import os

import psutil
from flask import Blueprint, current_app, jsonify
from flask.typing import ResponseReturnValue

from auth.cognito_utils import cognito_required
from database import DatabaseManager
from environment.app_env import AppEnv, EnvironmentConfigError
from environment.bootstrap import resolve_active_config
from routes.error_responses import error_payload, error_response, handle_route_errors

system_health_bp = Blueprint("system_health", __name__)

logger = logging.getLogger(__name__)

# Pool truth comes from the database layer (spec B3 / D2): there is deliberately NO
# local copy of "is the manager active" here. The old global was set from app.py and
# reported manager_active=false while 35 connections were open.
from services.database_connection import pool_kind, pool_size, scalability_manager_ref

_DB_STATS_TTL_SECONDS = 30
_db_stats_cache: dict | None = None
_db_stats_cached_at: float = 0.0


def set_scalability_manager(manager) -> None:
    """Deprecated no-op: kept so older call sites keep importing.

    The health payload reads the live pool state from the database layer; a cached
    reference could go stale (that was the bug).
    """
    return


def _collect_database_stats() -> dict:
    """Honest pool numbers, cached for 30 s so a health poll cannot add load."""
    global _db_stats_cache, _db_stats_cached_at

    import time as _time

    now = _time.monotonic()
    if (
        _db_stats_cache is not None
        and (now - _db_stats_cached_at) < _DB_STATS_TTL_SECONDS
    ):
        return _db_stats_cache

    configured_size = pool_size()
    stats: dict = {
        "pool_kind": pool_kind(),
        "pool_size": configured_size,
        # Alarm on INSTANCES, not users (spec B3 / D4): a monitor compares Threads_connected
        # against pool_size x live_instances x 1.2. 70 connections therefore reads as "two
        # instances during a deploy overlap", not "more users". Deploy overlap is expected.
        "connections_alarm_per_instance": round((configured_size or 0) * 1.2, 1),
        "connections_alarm_formula": "pool_size x live_instances x 1.2",
        "threads_connected": None,
        "idle_connections": None,
    }
    try:
        db = DatabaseManager()
        rows = db.execute_query(
            "SHOW GLOBAL STATUS WHERE Variable_name = 'Threads_connected'"
        )
        stats["threads_connected"] = int(rows[0]["Value"]) if rows else None
        # Scope the count to THIS process: compare against the host of our OWN connection
        # (id = CONNECTION_ID()). CURRENT_USER() cannot be used — MySQL returns the GRANT
        # host ('user@%') rather than the client host, and a user-only filter counts an
        # operator's probe session (or a second local client) as pool connections.
        idle = db.execute_query(
            """
            SELECT COUNT(*) AS idle
            FROM information_schema.processlist
            WHERE command = 'Sleep'
              AND SUBSTRING_INDEX(host, ':', 1) = (
                  SELECT SUBSTRING_INDEX(host, ':', 1)
                  FROM information_schema.processlist
                  WHERE id = CONNECTION_ID()
              )
            """
        )
        stats["idle_connections"] = int(idle[0]["idle"]) if idle else None
    except Exception as exc:  # never break health because a probe failed
        stats["error"] = str(exc)[:120]

    _db_stats_cache = stats
    _db_stats_cached_at = now
    return stats


@system_health_bp.route("/api/test", methods=["GET"])
@cognito_required(required_permissions=[])
def test(user_email, user_roles) -> ResponseReturnValue:
    """Test endpoint"""
    print("Test endpoint called", flush=True)
    return jsonify({"status": "Server is working"})


@system_health_bp.route("/api/status", methods=["GET"])
def get_status() -> ResponseReturnValue:
    """Get environment status - Public endpoint (no authentication required).

    Reports the RESOLVED target (schema is always ``finance``; TEST vs PRODUCTION
    comes from ``APP_ENV`` via the Environment_Resolver) rather than the retired
    legacy ``TEST_MODE`` / ``TEST_DB_NAME`` / ``testfinance`` switch, so this
    diagnostic cannot contradict the environment the app actually uses.
    """
    try:
        resolved = resolve_active_config(current_app.config)
    except EnvironmentConfigError as exc:
        # Fail-fast selector: log server-side only and return a stable,
        # non-sensitive label to this public endpoint (no exception text exposed).
        logger.warning("Status requested but APP_ENV is unresolved: %s", exc)
        return jsonify({"status": "error", "error": "environment_unresolved"}), 503

    try:
        # The Google-Drive folder toggle (TEST_FACTUREN_FOLDER_ID + TEST_MODE) remains
        # orthogonal to APP_ENV (per the audit note), so this display name follows the
        # resolved environment instead of re-reading the retired legacy flag.
        folder_name = (
            os.getenv("TEST_FACTUREN_FOLDER_NAME", "testFacturen")
            if resolved.app_env is AppEnv.TEST
            else os.getenv("FACTUREN_FOLDER_NAME", "Facturen")
        )

        return jsonify(
            {
                "status": "ok",
                "mode": resolved.mysql.target_label,
                "environment": resolved.app_env.value,
                "database": resolved.mysql.schema,
                "folder": folder_name,
            }
        )
    except Exception as e:
        return jsonify(
            {
                "status": "error",
                **error_payload(e, "Health check failed", include_success=False),
            }
        ), 500


@system_health_bp.route("/api/db-config", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
@handle_route_errors("System health request failed", include_success=False)
def get_db_config(user_email, user_roles) -> ResponseReturnValue:
    """Get database configuration (for diagnostics).

    S2 T6 (R1.1): SysAdmin-only. Exposes DB host/user/database and env-var
    presence, which is infrastructure information disclosure if left open —
    the JWT is now verified (via cognito_required) before any response.

    The environment/database values are reported from the RESOLVED target
    (``ResolvedConfig``), not the retired ``TEST_MODE`` / ``TEST_DB_NAME``
    (``testfinance``) switch, so this diagnostic matches how the app actually
    resolves its DB target.
    """
    try:
        resolved = resolve_active_config(current_app.config)

        # Get all possible database environment variables
        config = {
            "app_env": resolved.app_env.value,
            "mysql_target_label": resolved.mysql.target_label,
            "mysql_schema": resolved.mysql.schema,
            "DB_HOST": os.getenv("DB_HOST", "NOT_SET"),
            "RAILWAY_PRIVATE_DOMAIN": os.getenv("RAILWAY_PRIVATE_DOMAIN", "NOT_SET"),
            "DB_PORT": os.getenv("DB_PORT", "NOT_SET"),
            "DB_USER": os.getenv("DB_USER", "NOT_SET"),
            "MYSQL_USER": os.getenv("MYSQL_USER", "NOT_SET"),
            "DB_NAME": os.getenv("DB_NAME", "NOT_SET"),
            "MYSQL_DATABASE": os.getenv("MYSQL_DATABASE", "NOT_SET"),
            "computed_host": os.getenv(
                "DB_HOST", os.getenv("RAILWAY_PRIVATE_DOMAIN", "localhost")
            ),
            "computed_user": os.getenv("DB_USER", os.getenv("MYSQL_USER", "root")),
            "computed_database": resolved.mysql.schema,
            "computed_port": int(os.getenv("DB_PORT", "3306")),
        }

        # Don't expose password, just indicate if it's set
        config["DB_PASSWORD"] = "SET" if os.getenv("DB_PASSWORD") else "NOT_SET"
        config["MYSQL_PASSWORD"] = "SET" if os.getenv("MYSQL_PASSWORD") else "NOT_SET"

        return jsonify(config)
    except EnvironmentConfigError as e:
        return error_response(
            e, "Environment unresolved", status=503, include_success=False
        )


@system_health_bp.route("/api/db-test", methods=["GET"])
@cognito_required(required_roles=["SysAdmin"])
def test_db_connection(user_email, user_roles) -> ResponseReturnValue:
    """Test database connection (for diagnostics).

    S2 T6 (R1.1): SysAdmin-only. Connects to the DB and returns host/port/
    user/database — this both proves connectivity and leaks connection
    details, so the JWT is now verified before it runs.
    """
    try:
        db = DatabaseManager()

        # Try to connect and run a simple query
        result = db.execute_query("SELECT 1 as test")

        return jsonify(
            {
                "status": "success",
                "message": "Database connection successful",
                "config": {
                    "host": db.config["host"],
                    "port": db.config["port"],
                    "user": db.config["user"],
                    "database": db.config["database"],
                },
                "test_query_result": result,
            }
        )
    except Exception as e:
        return jsonify(
            {
                "status": "error",
                "message": "Health check failed",
                **error_payload(e, "Health check failed", include_success=False),
            }
        ), 500


@system_health_bp.route("/api/str/test", methods=["GET"])
@cognito_required(required_permissions=[])
def str_test(user_email, user_roles) -> ResponseReturnValue:
    """STR test endpoint"""
    print("STR test endpoint called", flush=True)
    return jsonify({"status": "STR endpoints working", "openpyxl_available": True})


@system_health_bp.route("/api/health", methods=["GET"])
def health() -> ResponseReturnValue:
    """Health check endpoint with scalability information - No authentication required"""
    health_info = {
        "status": "healthy",
        "endpoints": [
            "str/upload",
            "str/scan-files",
            "str/process-files",
            "str/save",
            "str/write-future",
        ],
        "scalability": {
            "manager_active": scalability_manager_ref() is not None,
            "concurrent_user_capacity": "10x baseline"
            if scalability_manager_ref()
            else "1x baseline",
        },
        "database": _collect_database_stats(),
    }

    manager = scalability_manager_ref()
    if manager is not None:
        # A health endpoint must never fail because the manager object is odd (a test double,
        # a partially initialised manager). Only JSON scalars are copied into the payload.
        try:
            health_status = manager.get_health_status() or {}
        except Exception as exc:
            health_status = {"error": str(exc)[:120]}

        for key in ("health_score", "status", "scalability_ready"):
            value = health_status.get(key) if isinstance(health_status, dict) else None
            if isinstance(value, (str, int, float, bool)) or value is None:
                health_info["scalability"][key] = value

    # Cache statistics
    health_info["caches"] = _collect_cache_stats()

    # Process memory info
    health_info["process"] = _collect_process_stats()

    return jsonify(health_info)


def _collect_cache_stats() -> dict:
    """Collect stats from all cache singletons. Wrapped in try/except per cache."""
    caches = {}

    # MutatiesCache stats
    try:
        from mutaties_cache import get_cache

        mutaties_cache = get_cache()
        stats = mutaties_cache.get_stats()
        caches["mutaties"] = {
            "tenants_loaded": stats.get("tenants_loaded", 0),
            "total_rows": stats.get("total_rows", 0),
            "memory_mb": stats.get("memory_mb", 0.0),
        }
    except Exception:
        caches["mutaties"] = {"error": "unavailable"}

    # BnbCache stats
    try:
        from bnb_cache import get_bnb_cache

        bnb_cache = get_bnb_cache()
        stats = bnb_cache.get_stats()
        caches["bnb"] = {
            "tenants_loaded": stats.get("tenants_loaded", 0),
            "total_rows": stats.get("total_rows", 0),
            "memory_mb": stats.get("memory_mb", 0.0),
        }
    except Exception:
        caches["bnb"] = {"error": "unavailable"}

    # QueryCache stats
    try:
        from duplicate_query_optimizer import get_query_optimizer

        optimizer = get_query_optimizer()
        stats = optimizer.cache.get_stats()
        caches["query_cache"] = {
            "entries": stats.get("total_entries", 0),
            "max_size": stats.get("max_size", 0),
            "hit_rate_percent": stats.get("hit_rate_percent", 0.0),
        }
    except Exception:
        caches["query_cache"] = {"error": "unavailable"}

    return caches


def _collect_process_stats() -> dict:
    """Collect process RSS and alert threshold."""
    alert_threshold_mb = int(os.environ.get("MEMORY_ALERT_THRESHOLD_MB", "512"))

    try:
        rss_bytes = psutil.Process().memory_info().rss
        rss_mb = round(rss_bytes / 1024 / 1024, 1)
    except Exception:
        rss_mb = 0.0

    result = {
        "rss_mb": rss_mb,
        "alert_threshold_mb": alert_threshold_mb,
    }

    if rss_mb > alert_threshold_mb:
        result["memory_alert"] = True

    return result


@system_health_bp.route("/api/google-drive/token-health", methods=["GET"])
@cognito_required(required_roles=["SysAdmin", "Tenant_Admin"])
def google_drive_token_health(user_email, user_roles) -> ResponseReturnValue:
    """Check Google Drive token health for all tenants"""
    from datetime import datetime

    from services.credential_service import CredentialService

    try:
        db = DatabaseManager()
        credential_service = CredentialService(db)

        tenants_result = db.execute_query(
            "SELECT DISTINCT administration FROM rekeningschema WHERE administration IS NOT NULL"
        )
        tenants = (
            [r["administration"] for r in tenants_result] if tenants_result else []
        )
        results = {}

        for tenant in tenants:
            try:
                token_data = credential_service.get_credential(
                    tenant, "google_drive_token"
                )

                if not token_data or "expiry" not in token_data:
                    results[tenant] = {
                        "status": "error",
                        "message": "Token not found",
                        "action_required": True,
                    }
                    continue

                # Parse expiry date
                expiry_str = token_data["expiry"]
                try:
                    expiry_date = datetime.fromisoformat(
                        expiry_str.replace("Z", "+00:00")
                    )
                except Exception:
                    try:
                        expiry_date = datetime.strptime(expiry_str, "%d-%m-%Y %H:%M:%S")
                    except Exception:
                        results[tenant] = {
                            "status": "error",
                            "message": f"Invalid expiry format: {expiry_str}",
                            "action_required": True,
                        }
                        continue

                now = datetime.now()
                if expiry_date.tzinfo:
                    from datetime import timezone

                    now = datetime.now(timezone.utc)

                days_until_expiry = (expiry_date - now).days

                if days_until_expiry < 0:
                    results[tenant] = {
                        "status": "expired",
                        "message": f"Token expired {abs(days_until_expiry)} days ago",
                        "expiry_date": expiry_str,
                        "action_required": True,
                        "recovery_steps": [
                            "python backend/refresh_google_token.py",
                            f"python scripts/credentials/migrate_credentials_to_db.py --tenant {tenant}",
                            "docker-compose restart backend",
                        ],
                    }
                elif days_until_expiry <= 7:
                    results[tenant] = {
                        "status": "warning",
                        "message": f"Token expires in {days_until_expiry} days",
                        "expiry_date": expiry_str,
                        "action_required": False,
                        "recommendation": "Refresh token soon",
                    }
                else:
                    results[tenant] = {
                        "status": "healthy",
                        "message": f"Token valid for {days_until_expiry} days",
                        "expiry_date": expiry_str,
                        "action_required": False,
                    }

            except Exception:
                results[tenant] = {
                    "status": "error",
                    "message": "Health check failed",
                    "action_required": True,
                }

        # Overall status
        overall_status = "healthy"
        if any(r["status"] == "expired" for r in results.values()):
            overall_status = "critical"
        elif any(r["status"] == "warning" for r in results.values()):
            overall_status = "warning"
        elif any(r["status"] == "error" for r in results.values()):
            overall_status = "error"

        return jsonify(
            {
                "overall_status": overall_status,
                "tenants": results,
                "checked_at": datetime.now().isoformat(),
            }
        )

    except Exception as e:
        return jsonify(
            {
                "overall_status": "error",
                "message": "Health check failed",
                **error_payload(e, "Health check failed", include_success=False),
            }
        ), 500
