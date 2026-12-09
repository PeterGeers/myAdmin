"""Unit tests: the STR summary is tenant-scoped (security-assessment-2026-12-08 R17 / task 18).

`STRDatabase.get_str_summary` used to run ``SELECT … FROM bnb GROUP BY channel`` with **no**
tenant predicate, so any holder of ``str_read`` for any tenant received every tenant's booking
performance, and `/api/str/summary` carried only `@cognito_required`.

`bnbfuture` (the source of `/api/str/future-trend`) has no ``administration`` column at all — its
DDL is `backend/src/str_bnb_aggregation.py:126-133` — so that half genuinely needs a migration and
is NOT fixed here.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

# Add src directory to Python path (mirrors backend/tests/conftest.py)
backend_dir = Path(__file__).parent.parent
src_dir = backend_dir / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from str_database import STRDatabase

ROW = {
    "total_bookings": 2,
    "total_nights": 7,
    "total_gross": 1200.00,
    "total_net": 900.00,
    "channel": "booking.com",
    "channel_count": 2,
}


def _database_with_fake_cursor(rows=None):
    database = object.__new__(STRDatabase)
    cursor = MagicMock()
    cursor.fetchall.return_value = rows if rows is not None else [ROW]
    connection = MagicMock()
    connection.cursor.return_value = cursor
    database.connection = connection
    return database, cursor


def test_query_is_scoped_by_administration():
    """The aggregate carries the tenant predicate — always, not only when a window is given."""
    database, cursor = _database_with_fake_cursor()

    database.get_str_summary(tenant="tenant-a")

    sql, params = cursor.execute.call_args.args
    assert "administration = %s" in sql
    assert params[0] == "tenant-a"


def test_date_window_still_applies():
    """The optional window is ANDed with the tenant predicate, not replacing it."""
    database, cursor = _database_with_fake_cursor()

    database.get_str_summary("2026-01-01", "2026-06-30", tenant="tenant-a")

    sql, params = cursor.execute.call_args.args
    assert "administration = %s" in sql
    assert "checkinDate BETWEEN %s AND %s" in sql
    assert params == ["tenant-a", "2026-01-01", "2026-06-30"]


def test_tenant_is_a_required_keyword_argument():
    """A caller cannot silently aggregate across tenants by omitting the tenant."""
    import inspect

    parameters = inspect.signature(STRDatabase.get_str_summary).parameters
    assert "tenant" in parameters
    assert parameters["tenant"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["tenant"].default is inspect.Parameter.empty


def test_the_returned_summary_shape_is_unchanged():
    """Only the scoping changed — the aggregation contract stays byte-compatible."""
    database, _ = _database_with_fake_cursor()

    summary = database.get_str_summary(tenant="tenant-a")

    assert summary == {
        "total_bookings": 2,
        "total_nights": 7,
        "total_gross": 1200.0,
        "total_net": 900.0,
        "channels": {"booking.com": 2},
    }


def test_a_database_error_still_degrades_to_an_empty_summary():
    """Unchanged behaviour: `DatabaseError` returns `{}` rather than raising."""
    from db_exceptions import DatabaseError

    database, cursor = _database_with_fake_cursor()
    cursor.execute.side_effect = DatabaseError("boom")

    assert database.get_str_summary(tenant="tenant-a") == {}