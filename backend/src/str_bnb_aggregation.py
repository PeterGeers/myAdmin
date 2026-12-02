"""BnB future-summary aggregation + its DDL guard for :class:`STRDatabase`.

Extracted VERBATIM from :mod:`str_database` (code-quality-fixes-2026-12-01 task 11): a pure
structural move, no behaviour change. ``write_bnb_future_summary`` AGGREGATES the planned
bookings into the ``bnbfuture`` shape and ``_ensure_bnbfuture_structure`` is the only DDL
this class issues; ``check_bnb_table_structure`` reports on it. Keeping the trio together
means the aggregate and the table it writes are read in one place.

Moved as a MIXIN so ``STRDatabase`` keeps a single instance identity and its
``DatabaseManager`` seams; the method bodies are unchanged, only their file moved.
"""

from __future__ import annotations

import logging

from db_exceptions import DatabaseError
from dialect_helpers import dialect

logger = logging.getLogger(__name__)

# Generic, caller-safe message returned instead of raw exception text; the full exception
# is logged server-side (CodeQL py/stack-trace-exposure). Same local-constant pattern the
# other DB services use (banking_service / banking_mutatie_service).
_GENERIC_ERROR = "An internal error occurred. Please try again later."

__all__ = ["STRBnbAggregationMixin"]


class STRBnbAggregationMixin:
    """The BnB future-summary aggregate + its table guard of :class:`STRDatabase` (mixin).

    Requires only ``self.connection`` / the ``DatabaseManager`` helpers; issues the class's
    only DDL.
    """

    def check_bnb_table_structure(self):
        """Check the actual structure of the bnb table"""
        try:
            cursor = self.connection.cursor()
            cursor.execute(dialect.describe_table("bnb"))
            columns = cursor.fetchall()
            cursor.close()

            return [col[0] for col in columns]
        except DatabaseError:
            return []

    def write_bnb_future_summary(self) -> dict:
        """Write current planned BNB data summary to bnbfuture table"""
        try:
            # First ensure the table structure is correct
            self._ensure_bnbfuture_structure()

            cursor = self.connection.cursor(dictionary=True)

            # Get current planned bookings summary by channel and listing
            query = """
            SELECT 
                channel,
                listing,
                SUM(amountGross) as amount,
                COUNT(*) as items
            FROM bnbplanned 
            GROUP BY channel, listing
            """

            cursor.execute(query)
            results = cursor.fetchall()

            if not results:
                cursor.close()
                return {"success": False, "message": "No planned bookings found"}

            # Get current date
            from datetime import date

            current_date = date.today().strftime("%Y-%m-%d")

            # Check for existing records with same date and delete them
            delete_query = "DELETE FROM bnbfuture WHERE date = %s"
            cursor.execute(delete_query, (current_date,))

            # Insert new records (exclude id field to use AUTO_INCREMENT)
            insert_query = """
            INSERT INTO bnbfuture (date, channel, listing, amount, items)
            VALUES (%s, %s, %s, %s, %s)
            """

            inserted = 0
            for row in results:
                values = (
                    current_date,
                    row["channel"],
                    row["listing"],
                    round(float(row["amount"]), 2),
                    row["items"],
                )
                cursor.execute(insert_query, values)
                inserted += 1

            self.connection.commit()
            cursor.close()

            return {
                "success": True,
                "inserted": inserted,
                "date": current_date,
                "summary": results,
            }

        except DatabaseError:
            logger.exception("STR database error")
            return {"success": False, "error": _GENERIC_ERROR}

    def _ensure_bnbfuture_structure(self):
        """Ensure bnbfuture table has proper AUTO_INCREMENT id field"""
        try:
            cursor = self.connection.cursor()

            # Check if table exists and get structure
            cursor.execute("SHOW TABLES LIKE 'bnbfuture'")
            if not cursor.fetchone():
                # Create table if it doesn't exist
                create_query = """
                CREATE TABLE bnbfuture (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    date DATE,
                    channel VARCHAR(50),
                    listing VARCHAR(100),
                    amount DECIMAL(10,2),
                    items INT
                )
                """
                cursor.execute(create_query)
            else:
                # Check if id field has AUTO_INCREMENT
                cursor.execute("SHOW CREATE TABLE bnbfuture")
                create_statement = cursor.fetchone()[1]

                if "AUTO_INCREMENT" not in create_statement:
                    # Add AUTO_INCREMENT to id field
                    cursor.execute(
                        "ALTER TABLE bnbfuture MODIFY id INT AUTO_INCREMENT PRIMARY KEY"
                    )

            self.connection.commit()
            cursor.close()

        except DatabaseError as e:
            print(f"Error ensuring bnbfuture structure: {e}")
            if cursor:
                cursor.close()
