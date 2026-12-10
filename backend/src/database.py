import logging
from typing import Any

import mysql.connector
from mysql.connector import pooling

from database_banking_queries import DatabaseBankingQueriesMixin
from db_exceptions import (
    ConnectionError,
    DatabaseError,
    IntegrityError,
    OperationalError,
)
from scalability_manager import resolve_pool_size
from services.database_connection import DatabaseConnectionMixin

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DatabaseManager(DatabaseConnectionMixin, DatabaseBankingQueriesMixin):
    _scalability_manager = None
    _use_scalability = True
    _legacy_pool = None
    _use_legacy_pool = True

    def __init__(self) -> None:
        self.config = self._resolve_mysql_config()

        # Try to initialize scalability manager
        self._initialize_scalability_manager()

        # Fallback to legacy pool if scalability manager fails
        if (
            not DatabaseManager._scalability_manager
            and DatabaseManager._use_legacy_pool
            and not DatabaseManager._legacy_pool
        ):
            try:
                pool_config = self.config.copy()
                pool_config.update(
                    {
                        "pool_name": "legacy_pool",
                        # Same source of truth as the scalability manager (spec B3, D1).
                        "pool_size": resolve_pool_size(),
                        "pool_reset_session": True,
                        "autocommit": False,
                    }
                )
                DatabaseManager._legacy_pool = pooling.MySQLConnectionPool(
                    **pool_config
                )
                logger.info(
                    "Legacy connection pool initialized with"
                    f" {resolve_pool_size()} connections"
                )
            except Exception as e:
                logger.warning(
                    f"⚠️ Legacy connection pool failed, using direct connections: {e}"
                )
                DatabaseManager._use_legacy_pool = False

    # Schema is ALWAYS "finance" for both TEST and PRODUCTION (Req 9.2). The two
    # environments are told apart by their RESOLVED connection target
    # (host/port/user/password), never by the schema name. The legacy
    # `TEST_DB_NAME`/`testfinance` switch has been removed (task 12).
    _SCHEMA = "finance"

    def execute_query(
        self,
        query: str,
        params: Any = None,
        fetch: bool = True,
        commit: bool = False,
        pool_type: str = "primary",
    ) -> Any:
        """Execute query with automatic connection management and scalability improvements"""
        # Determine optimal pool type based on query
        if pool_type == "primary" and (
            query.strip().upper().startswith(("SELECT", "SHOW", "DESCRIBE", "EXPLAIN"))
        ):
            if "pattern_" in query.lower() or "analytics" in query.lower():
                pool_type = "analytics"
            else:
                pool_type = "readonly"

        try:
            with self.get_cursor(pool_type=pool_type) as (cursor, conn):
                cursor.execute(query, params or ())
                if commit:
                    conn.commit()
                    return cursor.lastrowid if cursor.lastrowid else cursor.rowcount
                return cursor.fetchall() if fetch else None
        except IntegrityError as e:
            # Check for FK constraint violation (errno 1452) — preserve existing behavior
            original = e.original_error or e.__cause__
            errno = e.error_code
            if errno == 1452:
                msg = str(e)
                if "fk_mutaties_debet" in msg:
                    raise ValueError(
                        "Debet account does not exist in the chart of accounts (rekeningschema) "
                        "for this administration. Please check the account number."
                    ) from (original or e)
                elif "fk_mutaties_credit" in msg:
                    raise ValueError(
                        "Credit account does not exist in the chart of accounts (rekeningschema) "
                        "for this administration. Please check the account number."
                    ) from (original or e)
                else:
                    raise ValueError(f"Foreign key constraint violation: {msg}") from (
                        original or e
                    )
            raise
        except mysql.connector.IntegrityError as e:
            # Direct mysql.connector.IntegrityError (not yet wrapped by get_cursor)
            if e.errno == 1452:
                msg = str(e)
                if "fk_mutaties_debet" in msg:
                    raise ValueError(
                        "Debet account does not exist in the chart of accounts (rekeningschema) "
                        "for this administration. Please check the account number."
                    ) from e
                elif "fk_mutaties_credit" in msg:
                    raise ValueError(
                        "Credit account does not exist in the chart of accounts (rekeningschema) "
                        "for this administration. Please check the account number."
                    ) from e
                else:
                    raise ValueError(f"Foreign key constraint violation: {msg}") from e
            raise IntegrityError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e
        except mysql.connector.OperationalError as e:
            raise OperationalError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e
        except mysql.connector.InterfaceError as e:
            raise ConnectionError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e
        except mysql.connector.Error as e:
            raise DatabaseError(
                str(e), error_code=getattr(e, "errno", None), original_error=e
            ) from e

    def execute_ddl(self, statement: str) -> Any:
        """Execute a DDL statement (CREATE, ALTER, DROP) with auto-commit.

        For migration scripts that need database-specific DDL.
        """
        return self.execute_query(statement, fetch=False, commit=True)

    def execute_batch_queries(
        self, queries_with_params: list, commit: bool = True
    ) -> list:
        """Execute multiple queries in batch for better performance"""
        if not queries_with_params:
            return []

        # Use scalability manager for batch processing if available
        if DatabaseManager._scalability_manager:
            try:

                def execute_single_query(query_params: tuple) -> Any:
                    query, params = query_params
                    return self.execute_query(query, params, fetch=False, commit=False)

                results = DatabaseManager._scalability_manager.batch_process_items(
                    queries_with_params, execute_single_query
                )

                # Commit all changes at once
                if commit:
                    with self.get_cursor() as (cursor, conn):
                        conn.commit()

                return results
            except Exception as e:
                logger.warning(
                    f"⚠️ Batch processing failed, falling back to sequential: {e}"
                )

        # Fallback to sequential processing
        results = []
        with self.get_cursor() as (cursor, conn):
            for query, params in queries_with_params:
                cursor.execute(query, params or ())
                results.append(cursor.rowcount)

            if commit:
                conn.commit()

        return results

    def execute_async_query(
        self, query: str, params: Any = None, fetch: bool = True, commit: bool = False
    ) -> Any:
        """Execute query asynchronously using scalability manager"""
        if DatabaseManager._scalability_manager:
            future = DatabaseManager._scalability_manager.submit_async_task(
                "io", self.execute_query, query, params, fetch, commit
            )
            return future
        else:
            # Fallback to synchronous execution
            return self.execute_query(query, params, fetch, commit)

    def create_tables(self) -> None:
        self.execute_query(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                date DATE,
                description TEXT,
                amount DECIMAL(10,2),
                debet DECIMAL(10,2),
                credit DECIMAL(10,2),
                ref VARCHAR(255),
                ref3 VARCHAR(500),
                ref4 VARCHAR(255),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """,
            fetch=False,
            commit=True,
        )

    def get_bnb_lookup(self, lookup_type: str) -> Any:
        """Get BnB lookup data based on lookup type (e.g., 'bdc')"""
        return self.execute_query(
            "SELECT * FROM bnblookup WHERE bnblookup.lookUp LIKE %s", (lookup_type,)
        )

    def insert_transactions(self, transactions: list) -> None:
        with self.get_cursor(dictionary=False) as (cursor, conn):
            query = """
                INSERT INTO transactions (date, description, amount, debet, credit, ref, ref3, ref4)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """

            data = [
                (
                    t["date"],
                    t["description"],
                    t["amount"],
                    t["debet"],
                    t["credit"],
                    t.get("ref", ""),
                    t.get("ref3", ""),
                    t.get("ref4", ""),
                )
                for t in transactions
            ]

            cursor.executemany(query, data)
            conn.commit()

    def insert_transaction(
        self, transaction: dict, table_name: str = "mutaties"
    ) -> Any:
        """Insert a single transaction into the specified table"""
        administration = transaction.get("Administration") or transaction.get(
            "administration"
        )
        if not administration:
            raise ValueError(
                "Administration is required for tenant-scoped insert into mutaties"
            )

        return self.execute_query(
            f"""INSERT INTO {table_name} 
                (TransactionNumber, TransactionDate, TransactionDescription, TransactionAmount, 
                 Debet, Credit, ReferenceNumber, Ref1, Ref2, Ref3, Ref4, Administration)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                transaction.get("TransactionNumber", ""),
                transaction.get("TransactionDate", ""),
                transaction.get("TransactionDescription", ""),
                transaction.get("TransactionAmount", 0),
                transaction.get("Debet", ""),
                transaction.get("Credit", ""),
                transaction.get("ReferenceNumber", ""),
                transaction.get("Ref1", ""),
                transaction.get("Ref2", ""),
                transaction.get("Ref3", ""),
                transaction.get("Ref4", ""),
                administration,
            ),
            fetch=False,
            commit=True,
        )

    # Database optimization methods
    def get_migration_manager(self) -> Any:
        """Get database migration manager"""
        from database_migrations import DatabaseMigration

        return DatabaseMigration()

    def get_query_optimizer(self) -> Any:
        """Get query optimizer with caching"""
        from database_migrations import QueryOptimizer

        return QueryOptimizer()

    def optimize_database(self) -> Any:
        """Run database optimization"""
        migrator = self.get_migration_manager()
        return migrator.optimize_database()

    def check_indexes(self) -> Any:
        """Check database indexes"""
        migrator = self.get_migration_manager()
        return migrator.check_indexes()

    def create_recommended_indexes(self) -> Any:
        """Create recommended indexes"""
        migrator = self.get_migration_manager()
        return migrator.create_recommended_indexes()

    def cleanup_database(self) -> Any:
        """Run database cleanup"""
        migrator = self.get_migration_manager()
        return migrator.cleanup_database()

    def run_migrations(self) -> Any:
        """Run pending migrations"""
        migrator = self.get_migration_manager()
        return migrator.run_all_migrations()

    def get_migration_status(self) -> Any:
        """Get migration status"""
        migrator = self.get_migration_manager()
        return migrator.get_migration_status()

    def cached_query(
        self,
        query: str,
        params: Any = None,
        cache_key: str | None = None,
        ttl: int | None = None,
    ) -> Any:
        """Execute query with caching"""
        optimizer = self.get_query_optimizer()
        return optimizer.cached_query(query, params, cache_key, ttl)

    def analyze_query(self, query: str) -> Any:
        """Analyze query performance"""
        optimizer = self.get_query_optimizer()
        return optimizer.analyze_query(query)

    def optimize_query(self, query: str) -> Any:
        """Get query optimization suggestions"""
        optimizer = self.get_query_optimizer()
        return optimizer.optimize_query(query)

    def get_cache_stats(self) -> Any:
        """Get query cache statistics"""
        optimizer = self.get_query_optimizer()
        return optimizer.get_cache_stats()

    def clear_query_cache(self) -> Any:
        """Clear query cache"""
        optimizer = self.get_query_optimizer()
        return optimizer.clear_cache()

    # Scalability monitoring and management methods
    def get_scalability_statistics(self) -> Any:
        """Get comprehensive scalability statistics"""
        if DatabaseManager._scalability_manager:
            return DatabaseManager._scalability_manager.get_comprehensive_statistics()
        else:
            return {
                "scalability_manager": "Not initialized",
                "legacy_pool_active": DatabaseManager._use_legacy_pool,
                "direct_connections": not DatabaseManager._use_legacy_pool,
            }

    def get_scalability_health(self) -> Any:
        """Get scalability health status"""
        if DatabaseManager._scalability_manager:
            return DatabaseManager._scalability_manager.get_health_status()
        else:
            return {
                "health_score": 50,
                "status": "limited",
                "issues": ["Scalability manager not initialized"],
                "scalability_ready": False,
                "concurrent_user_capacity": "1x baseline",
                "recommendations": [
                    "Initialize scalability manager for 10x improvement"
                ],
            }

    def optimize_for_concurrency(self) -> dict[str, Any]:
        """Optimize database settings for high concurrency"""
        optimizations = []

        try:
            # Check current connection limits
            max_connections = self.execute_query(
                "SHOW VARIABLES LIKE 'max_connections'"
            )
            if max_connections:
                current_max = int(max_connections[0]["Value"])
                if current_max < 500:
                    optimizations.append(
                        {
                            "setting": "max_connections",
                            "current": current_max,
                            "recommended": 500,
                            "query": "SET GLOBAL max_connections = 500;",
                        }
                    )

            # Check thread cache size
            thread_cache = self.execute_query("SHOW VARIABLES LIKE 'thread_cache_size'")
            if thread_cache:
                current_cache = int(thread_cache[0]["Value"])
                if current_cache < 100:
                    optimizations.append(
                        {
                            "setting": "thread_cache_size",
                            "current": current_cache,
                            "recommended": 100,
                            "query": "SET GLOBAL thread_cache_size = 100;",
                        }
                    )

            # Check query cache
            query_cache = self.execute_query("SHOW VARIABLES LIKE 'query_cache_size'")
            if query_cache:
                current_cache = int(query_cache[0]["Value"])
                if current_cache < 268435456:  # 256MB
                    optimizations.append(
                        {
                            "setting": "query_cache_size",
                            "current": current_cache,
                            "recommended": 268435456,
                            "query": "SET GLOBAL query_cache_size = 268435456;",
                        }
                    )

            return {
                "optimizations_available": len(optimizations),
                "recommendations": optimizations,
                "scalability_impact": "2-3x improvement in concurrent performance",
            }

        except Exception:
            logger.exception("Error checking database optimization")
            return {
                "error": "An internal error occurred. Please try again later.",
                "optimizations_available": 0,
                "recommendations": [],
            }

    def get_connection_pool_status(self) -> dict[str, Any]:
        """Get detailed connection pool status"""
        status = {
            "scalability_manager_active": DatabaseManager._scalability_manager
            is not None,
            "legacy_pool_active": DatabaseManager._use_legacy_pool,
            "direct_connections_fallback": not DatabaseManager._use_legacy_pool
            and not DatabaseManager._scalability_manager,
        }

        if DatabaseManager._scalability_manager:
            status["scalability_stats"] = (
                DatabaseManager._scalability_manager.connection_pool.get_pool_statistics()
            )

        return status

    @classmethod
    def shutdown_scalability_manager(cls) -> None:
        """Shutdown scalability manager gracefully"""
        if cls._scalability_manager:
            cls._scalability_manager.shutdown()
            cls._scalability_manager = None
            logger.info("✅ Scalability manager shutdown complete")
