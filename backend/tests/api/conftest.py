"""
Shared fixtures for API tests.

Provides Flask test client, mock authentication, and mock AWS service fixtures
for all tests under backend/tests/api/.

Requirements: 7.1, 7.2, 7.3, 7.4, 7.5
Reference: .kiro/specs/missing-py-tests/design.md
"""
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def app(mock_env):
    """
    Create Flask app with all blueprints registered for testing.

    Uses mock_env to ensure no real environment variables leak in.
    Patches auth internals so blueprint registration doesn't trigger
    real Cognito or DB calls.
    """
    # Import the DatabaseManager-DERIVED classes BEFORE patching the base. A class body such
    # as `STRDatabase(..mixins.., DatabaseManager)` is evaluated at import time; with the base
    # patched to a MagicMock instance the class statement raises
    # "TypeError: metaclass conflict" (the mock is not a type), which surfaced as 39 setup
    # errors once the STR mixins landed (code-quality-fixes-2026-12-01 task 11). Importing the
    # module first builds it against the REAL base and caches it; the patch below still governs
    # every `DatabaseManager()` call the routes make during the test.
    import str_database  # noqa: F401 (builds STRDatabase against the real base)

    with patch('auth.cognito_utils.extract_user_credentials') as mock_creds, \
         patch('auth.role_cache.get_tenant_roles', return_value=['TenantAdmin']), \
         patch('database.DatabaseManager') as mock_db_class:

        mock_creds.return_value = ('test@example.com', ['TenantAdmin'], None)
        mock_db_class.return_value = MagicMock()

        from src.app import app as flask_app
        flask_app.config['TESTING'] = True
        yield flask_app


@pytest.fixture
def client(app):
    """
    Flask test client with application context.

    Wraps app.test_client() inside an application context so that
    request-scoped operations (like url_for) work correctly.
    """
    with app.test_client() as test_client, app.app_context():
        yield test_client


# Roles granted to every API contract test by default (see the autouse fixture
# below). Deliberately EXCLUDES SysAdmin/Administrators/System_CRUD: those carry
# the wildcard permission and would silently pass every permission gate, hiding
# the negative cases that assert a 403. The module roles below are the read+CRUD
# sets the suite actually exercises.
_API_DEFAULT_TENANT_ROLES = [
    "Finance_CRUD",
    "STR_CRUD",
    "ZZP_CRUD",
    "Members_CRUD",
    "Tenant_Admin",
]


@pytest.fixture(autouse=True)
def _resolve_roles_and_modules_without_db(monkeypatch):
    """Pin the DB-backed role + module lookups for the whole API tree.

    The Flask auth layer resolves a caller's module roles and module activation
    through MySQL (`auth.role_cache.get_tenant_roles`,
    `services.module_registry.has_module`, and the per-tenant function toggles).
    These API contract tests run with no database, so that lookup either raises
    `RoleDivergenceError` (turning a case into an ERROR) or 403s every
    module-gated route. Pinning all three to an authenticated, all-modules
    caller lets each test exercise the route's OWN logic. A test that asserts a
    *specific* role or the unauthenticated path still overrides these locally
    (autouse fixtures run first, so a test's own patch wins).

    Also drops ``COGNITO_POOL_KEYS`` for the duration of every test: importing
    ``src.app`` runs ``load_dotenv()``, which puts a REAL pool registry in the
    process env, so ``admin_pool_resolver`` would resolve a production pool id
    instead of the ``mock_env`` legacy ``COGNITO_USER_POOL_ID`` the tests assert
    on (task 22 — the last order-dependence this removes).
    """
    monkeypatch.delenv("COGNITO_POOL_KEYS", raising=False)
    with patch(
        "auth.role_cache.get_tenant_roles", return_value=list(_API_DEFAULT_TENANT_ROLES)
    ), patch(
        "services.module_registry.has_module", return_value=True
    ), patch(
        "services.tenant_function_service.TenantFunctionService.get_function_state",
        return_value=True,
    ), patch(
        # The app-level SecurityAudit middleware rejects any header-less POST
        # (no Content-Type) with 400 before the route runs. These are contract
        # tests for the ROUTES, and the middleware has its own unit coverage, so
        # neutralise it here rather than sprinkle Content-Type on every POST.
        "security_audit.SecurityAudit.validate_request_headers", return_value=True
    ), patch(
        # FORCE the documented base64 fallback for the whole API tree. Importing
        # `src.app` (done lazily by the `app` fixture) calls ``load_dotenv`` at
        # module import, which populates ``COGNITO_POOL_KEYS`` / ``COGNITO_*`` in
        # ``os.environ`` for the REST OF THE PROCESS — so whichever test first
        # touches `src.app` turns cryptographic verification ON and every later
        # test's unsigned mock token then 401s. That is exactly the cross-file
        # pollution task 20.8's sweep surfaced (a file passes alone, fails in a
        # combined run). Patching the verifier OFF makes the tree follow the same
        # path CI takes (no Cognito config): tokens are read via
        # ``cognito_base64``. A test that genuinely wants the verifier patches it
        # back locally (autouse fixtures run first, so its patch wins).
        "auth.cognito_utils._get_jwt_verifier", return_value=None
    ), patch(
        # With the verifier forced off, keep the H1 fail-closed gate from firing
        # (a dev box may export RAILWAY_ENVIRONMENT/REQUIRE_JWT_VERIFICATION),
        # so local dev exercises the same behaviour as CI.
        "auth.cognito_utils._jwt_verification_required", return_value=False
    ):
        yield


@pytest.fixture
def mock_auth():
    """
    Mock authentication returning TenantAdmin credentials.

    Patches extract_user_credentials to return a valid TenantAdmin user
    without requiring a real JWT token. Also patches tenant validation
    and role cache to allow tenant-scoped requests.

    Yields a dict with the Authorization header to include in requests
    and an X-Tenant header for tenant context.
    """
    with patch('auth.cognito_utils.extract_user_credentials') as mock_creds, \
         patch('auth.tenant_context.validate_tenant_access', return_value=(True, None)), \
         patch('auth.tenant_context.get_user_tenants', return_value=['test-tenant']), \
         patch('auth.role_cache.get_tenant_roles', return_value=['TenantAdmin']):

        mock_creds.return_value = ('test@example.com', ['TenantAdmin'], None)
        yield {
            'Authorization': 'Bearer test-token',
            'X-Tenant': 'test-tenant',
        }


@pytest.fixture
def mock_auth_sysadmin():
    """
    Mock authentication returning SysAdmin credentials.

    Patches extract_user_credentials to return a SysAdmin user who
    bypasses tenant validation. Useful for testing sysadmin-only routes.

    Yields a dict with the Authorization header to include in requests.
    """
    with patch('auth.cognito_utils.extract_user_credentials') as mock_creds, \
         patch('auth.tenant_context.validate_tenant_access', return_value=(True, None)), \
         patch('auth.tenant_context.get_user_tenants', return_value=[]), \
         patch('auth.role_cache.get_tenant_roles', return_value=['SysAdmin']):

        mock_creds.return_value = ('admin@myadmin.com', ['SysAdmin'], None)
        yield {
            'Authorization': 'Bearer sysadmin-token',
        }


@pytest.fixture
def mock_sns():
    """
    Mock AWS SNS publish calls.

    Patches boto3.client to return a mock SNS client with a successful
    publish response. Useful for testing notification-related endpoints.

    Yields the mock SNS client instance for assertion on publish calls.
    """
    with patch('boto3.client') as mock_client:
        mock_sns_client = MagicMock()
        mock_client.return_value = mock_sns_client
        mock_sns_client.publish.return_value = {'MessageId': 'test-msg-id'}
        yield mock_sns_client
