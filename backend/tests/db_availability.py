#!/usr/bin/env python3
"""Shared, BOUNDED database-availability probe for the backend test tree.

Why this exists
---------------
Some integration/api suites assert against a REAL MySQL (tenant isolation,
cached financial mutations, STR analytics). With no database configured they
used to report hard FAILURES that say nothing about the code — a useless signal
and a dangerous gate. Worse, ``DatabaseManager()`` against a black-holed host
blocks on connect far longer than any test job should wait: a HANG is worse than
a failure in CI, because it silently burns the whole job's wall-clock.

This is the ONE home for the guard that code-quality-fixes-2026-12-01 task 20.7
first wrote inline in ``tests/integration/test_multitenant_isolation.py``. Port
it to any suite that needs a real database via::

    from db_availability import database_available
    import pytest

    if not database_available():
        pytest.skip("needs a real MySQL (see the #database skill / steering 42)",
                    allow_module_level=True)

Steering 42 puts the environment on the operator: run the file where a database
is available (the nightly job that provides one), and it executes for real;
elsewhere it SKIPS LOUDLY instead of failing.
"""

from __future__ import annotations

import os
import socket

__all__ = ["database_available"]


def database_available(
    default_host: str = "127.0.0.1", default_port: int = 3306
) -> bool:
    """Return True iff a real MySQL answers (TEST -> local Docker / PROD -> Railway).

    The SOCKET probe runs FIRST with a hard 3s cap: ``DatabaseManager()`` against
    a black-holed host would otherwise block on connect indefinitely, and a hang
    is worse than a failure in CI. Only when the socket answers do we confirm
    with a trivial ``SELECT 1`` through the real DatabaseManager (so a proxy that
    accepts TCP but speaks no MySQL still reports "not available").
    """
    host = os.environ.get("DB_HOST") or os.environ.get("DB_HOST_TEST") or default_host
    try:
        port = int(
            os.environ.get("DB_PORT") or os.environ.get("DB_PORT_TEST") or default_port
        )
    except (TypeError, ValueError):
        port = default_port

    try:
        with socket.create_connection((host, port), timeout=3):
            pass
    except OSError:
        return False

    try:
        from database import DatabaseManager

        with DatabaseManager().get_cursor_only() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchall()
        return True
    except Exception:
        return False
