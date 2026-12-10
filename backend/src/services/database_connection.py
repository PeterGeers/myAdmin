"""Connection / pool / cursor management — the connection half of DatabaseManager.

Extracted from ``database.py`` (code-quality-fixes-2026-12-03 task 22). Two
deliberate adaptations vs a pure byte-verbatim move, both behaviour-preserving:

1. Class-level state (``_scalability_manager`` / ``_use_scalability`` / ``_legacy_pool`` /
   ``_use_legacy_pool``) can no longer be reached by naming ``DatabaseManager`` directly — a
   top-level ``from database import DatabaseManager`` here would be a circular import — so it
   goes through :func:`_dbm`, a LAZY accessor. ``_dbm()`` returns the same class object at call
   time EXCEPT when ``database`` has been evicted from ``sys.modules`` and re-imported (which
   ``tests/unit/test_env_import_safety.py`` does deliberately, to prove no import-time
   ``load_dotenv``): then it hands back a NEW class that diverges from the one the caller holds.
   ``_get_connection`` is therefore written against ``type(self)`` — equivalent to the old
   base-class pinning (a subclass falls through to the base for these flags, which neither
   ``DatabaseManager`` nor ``STRDatabase`` redefines), but immune to that divergence. The
   remaining ``_dbm()`` reads are on the scalability path, where a divergence degrades to
   "not initialised" (safe) rather than to a wrong answer — see ``_get_connection``'s note.
2. ``_drain_pending_results`` moved here from ``database.py``; its only callers were in
   ``get_cursor``.
"""

import logging
import os
import time
from contextlib import contextmanager
from typing import Any

import mysql.connector

from db_exceptions import (
    ConnectionError,
    DatabaseError,
    IntegrityError,
    OperationalError,
)

logger = logging.getLogger(__name__)


def _dbm():
    """Return the composed ``DatabaseManager`` class (lazy — avoids a circular import)."""
    from database import DatabaseManager

    return DatabaseManager


def _drain_pending_results(conn) -> None:
    """Consume any unread result set so releasing ``conn`` cannot raise.

    ``MySQLCursor.close()`` calls ``handle_unread_result()``, which raises
    ``InternalError("Unread result found")`` when a statement was executed but its rows
    were never fetched. Several call sites legitimately do that — a ``SELECT 1``
    connectivity probe, an existence check that only reads ``rowcount``, or
    ``fetch=False`` on a read — and the error would surface at close time as an opaque
    request-level failure ("Database initialization failed: Unread result found").

    Draining here (a) keeps those call sites working and (b) hands the connection back
    to the pool clean, so the next borrower cannot fail with the same error.

    Best-effort by design: draining must never mask the caller's own outcome.
    """
    try:
        if getattr(conn, "unread_result", False):
            conn.consume_results()
    except Exception as exc:  # draining is best-effort cleanup
        logger.debug("Could not drain unread results before closing: %s", exc)


class DatabaseConnectionMixin:
    """Connection resolution, pooling and the cursor/transaction context managers."""

    def _resolve_mysql_config(self) -> dict[str, Any]:
        """Build the MySQL connection config from the resolved environment target.

        Task 12 (test-environment spec, Req 9.1-9.6): the database is no longer
        chosen by a `TEST_DB_NAME`/`testfinance` switch. The schema is ALWAYS
        ``finance`` for both TEST and PRODUCTION; the two are distinguished by the
        resolved connection TARGET (host/port/user/password), not the schema name.

        Target resolution:
        - When ``APP_ENV`` is set, the Environment_Resolver maps it to a
          ``ResolvedConfig.mysql`` (:class:`ResolvedDbTarget`) that names the env
          vars holding this environment's connection values (``host_ref`` etc.).
          Those referenced vars are dereferenced from the environment here — the
          concrete credentials always come from env vars (Req 9.4), never source.
        - A referenced var that is absent falls back to the legacy ``DB_*`` chain,
          so local dev (Docker) and Railway both keep connecting unchanged.
        - When ``APP_ENV`` is unset (e.g. unit tests whose conftest seeds ``DB_*``
          but not ``APP_ENV``), resolution is skipped and the legacy ``DB_*`` chain
          is used directly. ``__init__`` must stay deployable, so a missing
          ``APP_ENV`` is NOT fail-fast here (the fail-fast selector lives in the
          app bootstrap / Consistency_Guard, not in every DatabaseManager).

        In all paths the schema is forced to ``finance`` and ``testfinance`` is
        never selected.
        """
        resolved_mysql = self._resolve_mysql_target()

        def _ref(ref_name: str | None, *fallback_names: str, default: str = "") -> str:
            """Dereference an env-var reference, else the legacy fallback chain."""
            if ref_name:
                value = os.getenv(ref_name)
                if value is not None:
                    return value
            for name in fallback_names:
                value = os.getenv(name)
                if value is not None:
                    return value
            return default

        host_ref = resolved_mysql.host_ref if resolved_mysql else None
        port_ref = resolved_mysql.port_ref if resolved_mysql else None
        user_ref = resolved_mysql.user_ref if resolved_mysql else None
        password_ref = resolved_mysql.password_ref if resolved_mysql else None

        host = _ref(host_ref, "DB_HOST", "RAILWAY_PRIVATE_DOMAIN", default="localhost")
        user = _ref(user_ref, "DB_USER", "MYSQL_USER", default="root")
        password = _ref(password_ref, "DB_PASSWORD", "MYSQL_PASSWORD", default="")
        port = _ref(port_ref, "DB_PORT", default="3306")

        return {
            "host": host,
            "user": user,
            "password": password,
            # Schema is ALWAYS the resolved schema `finance` (Req 9.2) — never
            # `testfinance`; the TEST/PROD distinction is the target, not the name.
            "database": self._SCHEMA,
            "port": int(port),
        }

    def _resolve_mysql_target(self) -> Any:
        """Return the resolved ``ResolvedDbTarget`` for the active APP_ENV, or None.

        Returns ``None`` (so the legacy ``DB_*`` chain is used) when ``APP_ENV`` is
        unset or the environment package cannot be resolved — keeping the
        constructor deployable in every context (including the unit-test suite,
        whose conftest seeds ``DB_*`` but not necessarily ``APP_ENV``). This method
        performs NO database I/O and never raises for a missing ``APP_ENV``.
        """
        raw_app_env = os.getenv("APP_ENV")
        if not raw_app_env or raw_app_env.strip() == "":
            return None
        try:
            from environment.app_env import parse_app_env
            from environment.environment_definition import ENVIRONMENT_DEFINITION
            from environment.resolver import resolve

            app_env = parse_app_env(raw_app_env)
            return resolve(app_env, ENVIRONMENT_DEFINITION).mysql
        except Exception as e:  # pragma: no cover - defensive, stays deployable
            logger.warning(
                "⚠️ Could not resolve MySQL target from APP_ENV=%r; "
                "falling back to DB_* env vars (schema still 'finance'): %s",
                raw_app_env,
                e,
            )
            return None

    def _initialize_scalability_manager(self) -> None:
        """Initialize scalability manager for advanced connection pooling"""
        if _dbm()._scalability_manager is None and _dbm()._use_scalability:
            try:
                # Import here to avoid circular imports
                from scalability_manager import get_scalability_manager

                _dbm()._scalability_manager = get_scalability_manager(self.config)
                logger.info(
                    "🚀 Scalability Manager initialized for database connections"
                )
            except Exception as e:
                logger.warning(
                    f"⚠️ Scalability Manager initialization failed, using legacy pool: {e}"
                )
                _dbm()._use_scalability = False

    def _get_db_config(self) -> dict[str, Any]:
        """Get database configuration for SQLAlchemy"""
        return self.config

    def _get_connection(self, pool_type: str = "primary") -> Any:
        """Get a RAW, caller-owned database connection. PRIVATE/INTERNAL.

        This accessor is private (Req 6.1): external modules MUST NOT call it.
        The only in-tree callers are internal to the DatabaseManager hierarchy
        (``get_cursor()``'s legacy fallback here, and the ``STRDatabase`` subclass
        constructor). Every other site uses the context-managed public API
        (``get_cursor`` / ``transaction`` / ``execute_query`` /
        ``execute_batch_queries`` / ``execute_ddl``).

        Callers of this accessor use the raw pattern
        ``conn = self._get_connection(); conn.cursor(...); ...; conn.close()`` and
        therefore own the connection's lifecycle.

        The scalability manager is DELIBERATELY bypassed here. Its
        ``get_database_connection()`` returns ``AdvancedConnectionPool.get_connection``,
        which is a ``@contextmanager`` that CLOSES the connection in its ``finally``
        when the ``with`` block exits. Returning it from this raw accessor either
        hands back a ``_GeneratorContextManager`` (no ``.cursor``) — the regression
        that turned every raw-pattern endpoint into an HTTP 500 — or, if we entered
        it here, an already-closed connection. Neither is a usable raw connection.
        The context-managed path is still used correctly by ``get_cursor`` /
        ``transaction`` inside a ``with`` block; only this raw accessor skips it.

        ``pool_type`` is accepted for signature compatibility but has no effect on
        the raw path (the legacy pool does not accept a pool type).
        """
        # Prefer the legacy pool: it returns a real pooled connection that the
        # caller closes itself.
        #
        # Read the flags off the INSTANCE's own class, not via the module-global
        # ``_dbm()`` accessor. ``_dbm()`` re-resolves ``database.DatabaseManager`` by a
        # fresh import, which can hand back a DIFFERENT class object when the module has
        # been evicted from ``sys.modules`` and re-imported — a legitimate technique used
        # by ``tests/unit/test_env_import_safety.py`` (it pops + re-imports ``database``
        # to prove no import-time ``load_dotenv``). In that window the caller's class and
        # ``_dbm()``'s class diverge, so an instance configured through
        # ``DatabaseManager._legacy_pool`` read as unconfigured here. The pre-split code
        # did not have this hole: it lived in ``database.py``, so its ``DatabaseManager``
        # global WAS the module object the caller had imported.
        #
        # ``type(self)`` is equivalent to pinning the base class: neither
        # ``DatabaseManager`` nor ``STRDatabase`` redefines these flags, so attribute
        # lookup on the subclass falls through to the base.
        cls = type(self)
        if cls._use_legacy_pool and cls._legacy_pool:
            try:
                return cls._legacy_pool.get_connection()
            except Exception as e:
                logger.warning(
                    f"⚠️ Legacy pool connection failed, using direct connection: {e}"
                )
                cls._use_legacy_pool = False

        # Final fallback to direct connection
        return mysql.connector.connect(**self.config)

    @contextmanager
    def transaction(self, pool_type: str = "primary") -> Any:
        """Context manager for multi-statement transactions.

        Usage:
            with db.transaction() as (cursor, conn):
                cursor.execute("INSERT ...", params1)
                cursor.execute("UPDATE ...", params2)
            # auto-commits on success, auto-rollbacks on exception
        """
        with self.get_cursor(pool_type=pool_type) as (cursor, conn):
            try:
                yield cursor, conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    @contextmanager
    def get_cursor(self, dictionary: bool = True, pool_type: str = "primary") -> Any:
        """Context manager for database operations with scalability improvements"""
        start_time = time.time()

        # Use scalability manager's connection context if available
        if _dbm()._scalability_manager:
            _yielded = False
            try:
                with _dbm()._scalability_manager.get_database_connection(
                    pool_type
                ) as conn:
                    cursor = conn.cursor(dictionary=dictionary)
                    try:
                        _yielded = True
                        yield cursor, conn
                    except mysql.connector.IntegrityError as e:
                        conn.rollback()
                        raise IntegrityError(
                            str(e),
                            error_code=getattr(e, "errno", None),
                            original_error=e,
                        ) from e
                    except mysql.connector.OperationalError as e:
                        conn.rollback()
                        raise OperationalError(
                            str(e),
                            error_code=getattr(e, "errno", None),
                            original_error=e,
                        ) from e
                    except mysql.connector.InterfaceError as e:
                        conn.rollback()
                        raise ConnectionError(
                            str(e),
                            error_code=getattr(e, "errno", None),
                            original_error=e,
                        ) from e
                    except mysql.connector.Error as e:
                        conn.rollback()
                        raise DatabaseError(
                            str(e),
                            error_code=getattr(e, "errno", None),
                            original_error=e,
                        ) from e
                    except Exception:
                        conn.rollback()
                        raise
                    finally:
                        # Drain any result the caller left pending BEFORE closing.
                        # ``MySQLCursor.close()`` calls ``handle_unread_result()``,
                        # which RAISES ``InternalError("Unread result found")`` when a
                        # statement was executed but never fetched — so a harmless
                        # "execute without fetching" (a ``SELECT 1`` probe, an
                        # existence check, ``fetch=False`` on a read) would otherwise
                        # surface as a request-level failure at close time. Draining
                        # also keeps the pooled connection clean for the next borrower.
                        _drain_pending_results(conn)
                        cursor.close()

                        # Record performance metrics
                        response_time = time.time() - start_time
                        _dbm()._scalability_manager.record_request_metrics(
                            response_time
                        )
                return
            except (DatabaseError, IntegrityError, ConnectionError, OperationalError):
                raise
            except Exception as e:
                # Only fall back to legacy if the scalability manager failed during setup
                # (before yield). If user code raised inside the yield, re-raise directly.
                if _yielded:
                    raise
                logger.warning(
                    f"⚠️ Scalability manager cursor failed, falling back: {e}"
                )

        # Fallback to legacy approach
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=dictionary)
        try:
            yield cursor, conn
        except mysql.connector.IntegrityError as e:
            conn.rollback()
            raise IntegrityError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e
        except mysql.connector.OperationalError as e:
            conn.rollback()
            raise OperationalError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e
        except mysql.connector.InterfaceError as e:
            conn.rollback()
            raise ConnectionError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e
        except mysql.connector.Error as e:
            conn.rollback()
            raise DatabaseError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e
        except Exception:
            conn.rollback()
            raise
        finally:
            # See the scalability-branch comment above: drain before close so an
            # unfetched statement cannot turn ``cursor.close()`` into an exception.
            _drain_pending_results(conn)
            cursor.close()
            conn.close()

    @contextmanager
    def get_cursor_only(
        self, dictionary: bool = True, pool_type: str = "primary"
    ) -> Any:
        """Cursor-only context manager for READ paths that never touch the connection.

        Identical lifecycle/exception semantics to get_cursor() (it delegates), but
        yields just the cursor so call sites don't unpack an unused conn (prevents
        the recurring RUF059 'unpacked variable conn is never used'). Use get_cursor()
        / transaction() when you DO need conn (commit/rollback).
        """
        with self.get_cursor(dictionary=dictionary, pool_type=pool_type) as (
            cursor,
            _conn,
        ):
            yield cursor


# ── Pool introspection (spec B3 / D2) ────────────────────────────────────────
# ONE source of truth for "which pool is in use". Health and the startup line read
# these instead of keeping their own copy of the answer (the old app.py global said
# "disabled" while a manager with 35 connections was running).


def scalability_manager_ref() -> Any:
    """The manager actually in use, or None when the legacy pool is. Never creates one."""
    return _dbm()._scalability_manager


def pool_kind() -> str:
    """Return "manager" when the scalability manager built the pool, else "legacy"."""
    if scalability_manager_ref() is not None:
        return "manager"
    return "legacy" if _dbm()._use_legacy_pool else "unknown"


def pool_size() -> int | None:
    """The configured pool size (the value both pool builders use)."""
    from scalability_manager import resolve_pool_size

    manager = scalability_manager_ref()
    if manager is not None:
        configured = getattr(getattr(manager, "config", None), "db_pool_size", None)
        try:
            return int(configured)
        except (TypeError, ValueError):
            return None  # a test double or an odd config: report nothing rather than break health
    try:
        return resolve_pool_size()
    except ValueError:
        return None
