"""Unit tests: the payout import is tenant-scoped (security-assessment-2026-12-08 R16).

``STRDatabase.update_from_payout`` used to run

    UPDATE bnb SET … WHERE reservationCode = %s AND channel = 'booking.com'

with **no** ``administration`` predicate, and the route that called it carried no
``@tenant_required()`` — so any holder of ``str_create`` for any tenant could rewrite
another tenant's booking financials by submitting that tenant's reservation codes.

These tests pin the fix without needing MySQL: a fake connection/cursor records the
SQL and parameters, which is enough to prove both statements are scoped and that a
foreign tenant's reservation code is never updated.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from unittest.mock import MagicMock

# Add src directory to Python path (mirrors backend/tests/conftest.py)
backend_dir = Path(__file__).parent.parent
src_dir = backend_dir / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from str_database import STRDatabase

UPDATES = [
    {
        "reservationCode": "ABC123",
        "amountGross": 450.0,
        "amountChannelFee": -50.0,
        "amountVat": 7.5,
        "amountTouristTax": 22.0,
        "amountNett": 370.5,
        "pricePerNight": 101.66,
        "sourceFile": "PAYOUT_test.csv",
    }
]


def _database_with_fake_connection(*, exists_for_tenant: bool = True):
    """Build an ``STRDatabase`` whose connection/cursor are mocks (no MySQL).

    ``object.__new__`` bypasses ``__init__``, so no real connection is attempted —
    which also keeps the unit-test connection guard satisfied.
    """
    database = object.__new__(STRDatabase)
    cursor = MagicMock()
    cursor.fetchone.return_value = {"id": 1} if exists_for_tenant else None
    connection = MagicMock()
    connection.cursor.return_value = cursor
    database.connection = connection
    return database, cursor


def test_tenant_is_a_required_argument():
    """A caller cannot silently omit the tenant (that omission WAS the defect)."""
    parameters = inspect.signature(STRDatabase.update_from_payout).parameters

    assert "tenant" in parameters
    assert parameters["tenant"].default is inspect.Parameter.empty


def test_existence_check_is_scoped_by_administration():
    """The SELECT that decides 'does this booking exist?' carries the tenant predicate."""
    database, cursor = _database_with_fake_connection()

    database.update_from_payout(UPDATES, tenant="tenant-a")

    select_sql, select_params = cursor.execute.call_args_list[0].args
    assert "administration = %s" in select_sql
    assert select_params == ("ABC123", "tenant-a")


def test_update_statement_is_scoped_by_administration():
    """The UPDATE itself carries the tenant predicate and receives the tenant."""
    database, cursor = _database_with_fake_connection()

    database.update_from_payout(UPDATES, tenant="tenant-a")

    update_sql, update_values = cursor.execute.call_args_list[1].args
    assert "administration = %s" in update_sql
    assert update_values[-1] == "tenant-a"
    assert update_values[-2] == "ABC123"


def test_another_tenants_reservation_is_not_found_and_never_updated():
    """Tenant A reporting tenant B's reservation updates nothing (the R16 exploit)."""
    database, cursor = _database_with_fake_connection(exists_for_tenant=False)

    result = database.update_from_payout(UPDATES, tenant="tenant-a")

    assert result["updated"] == 0
    assert result["not_found"] == ["ABC123"]
    # Only the scoped SELECT ran — no UPDATE was ever issued.
    assert cursor.execute.call_count == 1


def test_a_known_reservation_is_updated_for_its_own_tenant():
    """The happy path still updates when the booking belongs to the caller's tenant."""
    database, cursor = _database_with_fake_connection(exists_for_tenant=True)

    result = database.update_from_payout(UPDATES, tenant="tenant-a")

    assert result["updated"] == 1
    assert result["not_found"] == []
    assert cursor.execute.call_count == 2
    database.connection.commit.assert_called_once()


def test_empty_update_list_short_circuits_without_touching_the_database():
    """No updates means no statements (unchanged behaviour)."""
    database, cursor = _database_with_fake_connection()

    result = database.update_from_payout([], tenant="tenant-a")

    assert result["updated"] == 0
    assert result["errors"] == ["No updates provided"]
    cursor.execute.assert_not_called()