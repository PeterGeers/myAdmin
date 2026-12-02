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


@pytest.fixture(autouse=True)
def _no_ambient_cognito_verification(monkeypatch):
    """Pin integration tests to the documented base64 token fallback.

    Collecting this tree imports modules that import ``src.app``, whose module-level
    ``load_dotenv()`` puts a REAL ``COGNITO_POOL_KEYS`` / ``COGNITO_*`` set in
    ``os.environ`` for the REST OF THE PROCESS. That silently turns cryptographic JWT
    verification ON, so every tenant-filtering / multitenant test that mints an
    unsigned or ``test-secret`` token then 401s ("Token failed verification; no tenants
    granted: InvalidTokenError"). The symptom is the classic order-dependence of task
    20.8: the file passes ALONE (nothing imported ``src.app``) and fails in the combined
    run.

    Forcing ``_get_jwt_verifier`` to ``None`` plus ``_jwt_verification_required`` to
    False makes the tree follow the path CI takes (no Cognito config): tokens are read
    via ``cognito_base64``. A test that genuinely wants verification patches it back
    itself (autouse fixtures run first, so the local patch wins), and the S3/S4
    token-contract suites build a ``JWTVerifier`` explicitly, so they keep full
    coverage. Same remedy as ``tests/api/conftest.py`` (task 22).
    """
    from unittest.mock import patch

    monkeypatch.delenv("COGNITO_POOL_KEYS", raising=False)
    with patch("auth.cognito_utils._get_jwt_verifier", return_value=None), patch(
        "auth.cognito_utils._jwt_verification_required", return_value=False
    ):
        yield
