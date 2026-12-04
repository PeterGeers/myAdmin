"""Budget LINE write ops — the line half of BudgetMutationService.

Extracted verbatim from ``services/budget_mutation_service.py``
(code-quality-fixes-2026-12-03 task 22). The three line ops (create / update /
delete) reach the DB and the monetary helpers through ``self`` (``self.db`` /
``self.round_monetary`` / ``self.divide_annual``), which the composed
:class:`BudgetMutationService` supplies — so the mixin carries no state.
"""

from decimal import Decimal
from typing import Any

from db_exceptions import IntegrityError


class BudgetLineOpsMixin:
    """Create / update / delete budget lines, composed into BudgetMutationService."""

    # -------------------------------------------------------------------------
    # Budget Line Entry
    # -------------------------------------------------------------------------

    def create_line(
        self,
        administration: str,
        version_id: int,
        account_code: str,
        period_mode: str,
        amounts: list[float] | None = None,
        annual_amount: float | None = None,
        detail_dimension_type: str | None = None,
        detail_dimension_value: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """
        Create a new budget line for a version.

        Args:
            administration: Tenant identifier.
            version_id: The budget version to add the line to.
            account_code: Ledger account code.
            period_mode: 'Monthly' or 'Annual'.
            amounts: List of 12 monthly amounts (required for Monthly mode).
            annual_amount: Single annual amount (required for Annual mode).
            detail_dimension_type: Optional dimension type ('platform' or 'ReferenceNumber').
            detail_dimension_value: Optional dimension value.
            notes: Optional notes (e.g. AI reasoning).

        Returns:
            Dict with 'success' and 'data' or 'error'.
        """
        # Compute 12 monthly amounts based on period_mode
        if period_mode == "Monthly":
            if amounts is None or len(amounts) != 12:
                return {
                    "success": False,
                    "error": "Monthly mode requires exactly 12 amounts",
                }
            monthly_amounts = [self.round_monetary(Decimal(str(a))) for a in amounts]
        elif period_mode == "Annual":
            if annual_amount is None:
                return {
                    "success": False,
                    "error": "Annual mode requires an annual_amount",
                }
            monthly_amounts = self.divide_annual(Decimal(str(annual_amount)))
        else:
            return {
                "success": False,
                "error": "Invalid period_mode. Use 'Monthly' or 'Annual'",
            }

        # Build dimension description for error messages
        dim_desc = (
            f"{detail_dimension_type}={detail_dimension_value}"
            if detail_dimension_type
            else "none"
        )

        try:
            line_id = self.db.execute_query(
                """
                INSERT INTO budget_lines
                    (version_id, administration, account_code, period_mode,
                     detail_dimension_type, detail_dimension_value, notes,
                     month_01, month_02, month_03, month_04, month_05, month_06,
                     month_07, month_08, month_09, month_10, month_11, month_12)
                VALUES (%s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s)
                """,
                (
                    version_id,
                    administration,
                    account_code,
                    period_mode,
                    detail_dimension_type,
                    detail_dimension_value,
                    notes,
                    *monthly_amounts,
                ),
                fetch=False,
                commit=True,
            )
        except IntegrityError:
            return {
                "success": False,
                "error": f"Budget line already exists for account {account_code} with dimension {dim_desc}",
            }

        total = sum(monthly_amounts)
        return {
            "success": True,
            "data": {
                "id": line_id,
                "account_code": account_code,
                "total": float(total),
            },
        }

    def update_line(
        self,
        administration: str,
        line_id: int,
        amounts: list[float] | None = None,
        annual_amount: float | None = None,
    ) -> dict[str, Any]:
        """
        Update a budget line's monthly amounts.

        Args:
            administration: Tenant identifier.
            line_id: The budget line ID.
            amounts: List of 12 monthly amounts (for Monthly update).
            annual_amount: Single annual amount (for Annual update).

        Returns:
            Dict with 'success' and 'data' or 'error'.

        Validates: Requirements 3.1, 3.2, 3.5
        """
        # Fetch existing line with tenant check
        results = self.db.execute_query(
            """
            SELECT id, version_id, account_code, period_mode
            FROM budget_lines
            WHERE id = %s AND administration = %s
            """,
            (line_id, administration),
        )

        if not results:
            return {"success": False, "error": "Budget line not found"}

        line = results[0]

        # Compute new monthly amounts
        if amounts is not None:
            if len(amounts) != 12:
                return {
                    "success": False,
                    "error": "Monthly mode requires exactly 12 amounts",
                }
            monthly_amounts = [self.round_monetary(Decimal(str(a))) for a in amounts]
        elif annual_amount is not None:
            monthly_amounts = self.divide_annual(Decimal(str(annual_amount)))
        else:
            return {
                "success": False,
                "error": "Provide either amounts (12 values) or annual_amount",
            }

        self.db.execute_query(
            """
            UPDATE budget_lines
            SET month_01 = %s, month_02 = %s, month_03 = %s, month_04 = %s,
                month_05 = %s, month_06 = %s, month_07 = %s, month_08 = %s,
                month_09 = %s, month_10 = %s, month_11 = %s, month_12 = %s
            WHERE id = %s AND administration = %s
            """,
            (*monthly_amounts, line_id, administration),
            fetch=False,
            commit=True,
        )

        total = sum(monthly_amounts)
        return {
            "success": True,
            "data": {
                "id": line_id,
                "account_code": line["account_code"],
                "total": float(total),
            },
        }

    def delete_line(self, administration: str, line_id: int) -> dict[str, Any]:
        """
        Delete a budget line.

        Args:
            administration: Tenant identifier.
            line_id: The budget line ID to delete.

        Returns:
            Dict with 'success' and 'data' or 'error'.

        Validates: Requirements 3.4
        """
        # Verify line exists and belongs to tenant
        results = self.db.execute_query(
            """
            SELECT id FROM budget_lines
            WHERE id = %s AND administration = %s
            """,
            (line_id, administration),
        )

        if not results:
            return {"success": False, "error": "Budget line not found"}

        self.db.execute_query(
            "DELETE FROM budget_lines WHERE id = %s AND administration = %s",
            (line_id, administration),
            fetch=False,
            commit=True,
        )

        return {"success": True, "data": {"id": line_id, "deleted": True}}
