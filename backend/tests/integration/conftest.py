"""Shared fixtures for backend integration tests.

Opt-in DB guard
---------------
Integration suites that assert against a REAL MySQL should skip cleanly when no
database is configured rather than fail. Use the shared, bounded
:func:`tests.db_availability.database_available` probe via EITHER pattern:

Module-level (whole file needs a DB)::

    import pytest
    from db_availability import database_available

    pytestmark = [pytest.mark.integration]

    if not database_available():
        pytest.skip("needs a real MySQL", allow_module_level=True)

Per-test (only some cases need one)::

    def test_x(db_available):
        if not db_available:
            pytest.skip("needs a real MySQL")

The probe is bounded (3s socket-first) so a black-holed host can never hang the
job. See steering 34 (backend testing) / steering 42 (local DynamoDB).
"""

import pytest
from db_availability import database_available


@pytest.fixture(scope="session")
def db_available() -> bool:
    """True iff a real MySQL answers; cached once per test session."""
    return database_available()
