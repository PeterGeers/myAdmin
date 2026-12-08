"""Unit tests: pattern-storage stats degrade without leaking the exception.

security-assessment-2026-12-08 task 16 (the last 3 `py/stack-trace-exposure` alerts).

`get_incremental_update_stats` / `get_pattern_storage_stats` caught any exception and put
`str(e)` into the returned dict. Those dicts are *served to the client* — `storage_stats`
directly by `/api/patterns/analyze` and `/api/patterns/stats`, and again inside
`get_pattern_summary`'s payload — so one embed reached three responses.

The fix keeps the graceful-degradation contract (same keys, same `False` flags) and replaces
the exception text with a static, caller-safe message, logging the exception server-side
with its stack.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

# Add src directory to Python path (mirrors backend/tests/conftest.py)
backend_dir = Path(__file__).parent.parent
src_dir = backend_dir / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from pattern_storage import (
    get_incremental_update_stats,
    get_pattern_storage_stats,
)

SECRET = "secret-internal-table-name"


def _db_that_fails() -> MagicMock:
    db = MagicMock()
    db.execute_query.side_effect = Exception(SECRET)
    return db


def test_storage_stats_failure_is_caller_safe():
    """A failing DB yields the static message, not the exception text."""
    stats = get_pattern_storage_stats(_db_that_fails(), "tenant-a")

    assert stats["error"] == "Could not retrieve storage stats"
    assert stats["database_storage_active"] is False
    assert SECRET not in json.dumps(stats)


def test_incremental_stats_failure_is_caller_safe():
    """Same contract for the incremental-stats path."""
    stats = get_incremental_update_stats(_db_that_fails(), "tenant-a")

    assert stats["error"] == "Could not retrieve incremental update stats"
    assert stats["incremental_updates_available"] is False
    # The tenant is preserved: the caller needs to know which tenant degraded.
    assert stats["administration"] == "tenant-a"
    assert SECRET not in json.dumps(stats)


def test_the_exception_is_logged_with_its_stack(caplog):
    """Dropping the text from the response must not drop it from the server log."""
    with caplog.at_level("ERROR"):
        get_pattern_storage_stats(_db_that_fails(), "tenant-a")

    records = [r for r in caplog.records if "Could not retrieve storage stats" in r.getMessage()]
    assert records, "the failure must be logged server-side"
    assert records[0].exc_info is not None, "the log line must carry the stack"


def test_the_summary_payload_does_not_carry_exception_text():
    """`get_pattern_summary` re-serves `storage_stats` — that was the third sink."""
    from pattern_analyzer import PatternAnalyzer

    analyzer = object.__new__(PatternAnalyzer)
    analyzer.db = _db_that_fails()

    stats = analyzer.get_pattern_storage_stats("tenant-a")

    assert SECRET not in json.dumps(stats)


def test_success_path_has_no_error_key():
    """The happy path must not gain an `error` key (the shape is a contract)."""
    db = MagicMock()
    db.execute_query.side_effect = [
        [{"count": 3}],  # verb pattern count
        [
            {
                "last_analysis_date": "2026-01-01",
                "transactions_analyzed": 10,
                "patterns_discovered": 3,
            }
        ],  # metadata
        [{"count": 100}],  # transaction count
    ]

    stats = get_pattern_storage_stats(db, "tenant-a")

    assert "error" not in stats
    assert stats["database_storage_active"] is True
    assert stats["administration"] == "tenant-a"