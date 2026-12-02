"""API contract tests for the landing-page admin endpoint modules.

``routes/landing_page_routes/`` is split into per-concern endpoint modules. Six of them —
``sysadmin_endpoints``, ``domain_endpoints``, ``draft_endpoints``, ``version_endpoints``,
``branding_endpoints``, ``slug_endpoints`` — had no path-level test at all: they were the only
route modules neither named nor path-covered by ``route_coverage.txt`` (code-quality-fixes-
2026-12-01 task 5). The services behind them have unit tests; what was missing is the ROUTE
contract, so this file pins three things per module:

1. the auth/tenant guard on EVERY route (a token-less request is 401/403);
2. one happy path through the real handler + decorators, asserting the ``{success, data}``
   envelope (services are patched on the ``routes.landing_page_routes`` package namespace,
   which is exactly how these modules resolve them at call time);
3. a failing service maps through the shared ``error_response`` envelope — generic message +
   ``error_id``, never the exception text (steering 30 / the CodeQL stack-trace class).

These routes edit a tenant's PUBLIC landing page (or trigger the domain-verification job), so
an unguarded or silently-failing handler here is a real exposure.

Reference: .kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-2026-12-01/
"""

import json
from unittest.mock import MagicMock, patch

import pytest

#: (method, path) for every route in the six modules — the auth-guard matrix.
#: Path params use a concrete value so the router matches the route a client would.
_LANDING_PAGE_ADMIN_ROUTES = [
    ("POST", "/api/sysadmin/domains/verify-pending"),
    ("GET", "/api/landing/domains"),
    ("POST", "/api/landing/domains/jabaki/enable"),
    ("POST", "/api/landing/domains/jabaki/disable"),
    ("POST", "/api/landing/domains/custom"),
    ("POST", "/api/landing/domains/custom/verify"),
    ("DELETE", "/api/landing/domains/custom"),
    ("GET", "/api/landing/draft"),
    ("PUT", "/api/landing/draft"),
    ("GET", "/api/landing/slug"),
    ("PUT", "/api/landing/slug"),
    ("POST", "/api/landing/slug/validate"),
    ("GET", "/api/landing/branding"),
    ("PUT", "/api/landing/branding"),
    ("GET", "/api/landing/versions"),
    ("GET", "/api/landing/version/3"),
    ("DELETE", "/api/landing/version/3"),
    ("POST", "/api/landing/rollback"),
    ("POST", "/api/landing/publish"),
    ("POST", "/api/landing/unpublish"),
]


@pytest.fixture
def tenant_admin_auth():
    """Authenticated Tenant_Admin for the tenant-scoped landing-page routes."""
    with (
        patch("auth.cognito_utils.extract_user_credentials") as mock_creds,
        patch("auth.tenant_context.validate_tenant_access", return_value=(True, None)),
        patch("auth.tenant_context.get_user_tenants", return_value=["test-tenant"]),
        patch("auth.role_cache.get_tenant_roles", return_value=["Tenant_Admin"]),
    ):
        mock_creds.return_value = ("admin@example.com", ["Tenant_Admin"], None)
        yield {
            "Authorization": "Bearer test-token",
            "X-Tenant": "test-tenant",
        }


@pytest.fixture
def sysadmin_auth():
    """Authenticated SysAdmin for the domain-verification trigger (allow_sysadmin)."""
    with (
        patch("auth.cognito_utils.extract_user_credentials") as mock_creds,
        patch("auth.tenant_context.validate_tenant_access", return_value=(True, None)),
        patch("auth.tenant_context.get_user_tenants", return_value=["test-tenant"]),
        patch("auth.role_cache.get_tenant_roles", return_value=["SysAdmin"]),
    ):
        mock_creds.return_value = ("sysadmin@example.com", ["SysAdmin"], None)
        yield {
            "Authorization": "Bearer test-token",
            "X-Tenant": "test-tenant",
        }


def _body(response):
    return json.loads(response.data)


class TestLandingPageAdminAuthGuard:
    """Every route in the six modules is behind the verified auth + tenant guard."""

    @pytest.mark.parametrize(
        "method,path",
        _LANDING_PAGE_ADMIN_ROUTES,
        ids=[route[1] for route in _LANDING_PAGE_ADMIN_ROUTES],
    )
    def test_route_rejects_an_unauthenticated_caller(self, client, method, path):
        auth_error = {
            "statusCode": 401,
            "body": '{"error": "Unauthorized", "message": "Missing or invalid token"}',
        }
        with patch(
            "auth.cognito_utils.extract_user_credentials",
            return_value=(None, None, auth_error),
        ):
            response = client.open(path, method=method)
        assert response.status_code in (401, 403), (method, path, response.status_code)


# ============================================================================
# One happy path + one error-envelope path per module
# ============================================================================


class TestSysadminEndpoints:
    def test_verify_pending_returns_the_job_result(self, client, sysadmin_auth):
        with patch(
            "services.domain_verification_job.run_domain_verification_check",
            return_value={"processed": 2, "activated": 1, "failed": 0, "pending": 1},
        ) as mock_job:
            response = client.post(
                "/api/sysadmin/domains/verify-pending", headers=sysadmin_auth
            )
        assert response.status_code == 200
        body = _body(response)
        assert body["success"] is True
        assert body["data"]["activated"] == 1
        mock_job.assert_called_once_with()

    def test_verify_pending_job_failure_returns_the_error_envelope(
        self, client, sysadmin_auth
    ):
        with patch(
            "services.domain_verification_job.run_domain_verification_check",
            side_effect=RuntimeError("acm exploded: internal-detail"),
        ):
            response = client.post(
                "/api/sysadmin/domains/verify-pending", headers=sysadmin_auth
            )
        assert response.status_code == 500
        body = _body(response)
        assert body["success"] is False
        assert body["error"] == "Error running domain verification check"
        assert body["error_id"]
        assert "internal-detail" not in response.data.decode()


class TestDraftEndpoints:
    def test_get_draft_returns_the_draft_for_the_tenant_slug(
        self, client, tenant_admin_auth
    ):
        slug_service = MagicMock()
        slug_service.get_slug.return_value = "test-tenant"
        page_service = MagicMock()
        page_service.get_draft.return_value = {"version": 4, "sections": []}
        with (
            patch(
                "routes.landing_page_routes._get_slug_service",
                return_value=slug_service,
            ),
            patch(
                "routes.landing_page_routes._get_landing_page_service",
                return_value=page_service,
            ),
        ):
            response = client.get("/api/landing/draft", headers=tenant_admin_auth)
        assert response.status_code == 200
        body = _body(response)
        assert body["success"] is True
        assert body["data"]["version"] == 4
        page_service.get_draft.assert_called_once_with("test-tenant")

    def test_save_draft_rejects_a_non_list_sections_body(
        self, client, tenant_admin_auth
    ):
        response = client.put(
            "/api/landing/draft",
            headers=tenant_admin_auth,
            json={"sections": {"not": "a list"}},
        )
        assert response.status_code == 400
        assert _body(response)["error"] == "Field 'sections' must be a list"

    def test_save_draft_without_a_slug_returns_400(self, client, tenant_admin_auth):
        slug_service = MagicMock()
        slug_service.get_slug.return_value = None
        with patch(
            "routes.landing_page_routes._get_slug_service", return_value=slug_service
        ):
            response = client.put(
                "/api/landing/draft", headers=tenant_admin_auth, json={"sections": []}
            )
        assert response.status_code == 400
        assert _body(response)["error"] == "No slug configured for this tenant"

    def test_get_draft_service_failure_returns_the_error_envelope(
        self, client, tenant_admin_auth
    ):
        with patch(
            "routes.landing_page_routes._get_slug_service",
            side_effect=RuntimeError("boom: internal-detail"),
        ):
            response = client.get("/api/landing/draft", headers=tenant_admin_auth)
        assert response.status_code == 500
        body = _body(response)
        assert body["success"] is False
        assert body["error"] == "Error getting draft"
        assert body["error_id"]
        assert "internal-detail" not in response.data.decode()


class TestSlugEndpoints:
    def test_get_slug_returns_the_current_slug(self, client, tenant_admin_auth):
        slug_service = MagicMock()
        slug_service.get_slug.return_value = "my-company"
        with patch(
            "routes.landing_page_routes._get_slug_service", return_value=slug_service
        ):
            response = client.get("/api/landing/slug", headers=tenant_admin_auth)
        assert response.status_code == 200
        assert _body(response)["data"]["slug"] == "my-company"

    def test_set_slug_persists_the_trimmed_slug(self, client, tenant_admin_auth):
        slug_service = MagicMock()
        slug_service.set_slug.return_value = {
            "success": True,
            "data": {"slug": "new-slug"},
        }
        with patch(
            "routes.landing_page_routes._get_slug_service", return_value=slug_service
        ):
            response = client.put(
                "/api/landing/slug",
                headers=tenant_admin_auth,
                json={"slug": "  new-slug  "},
            )
        assert response.status_code == 200
        assert _body(response)["success"] is True
        slug_service.set_slug.assert_called_once_with(
            "test-tenant", "new-slug", user_email="admin@example.com"
        )

    def test_set_slug_requires_the_slug_field(self, client, tenant_admin_auth):
        response = client.put(
            "/api/landing/slug", headers=tenant_admin_auth, json={"other": 1}
        )
        assert response.status_code == 400
        assert _body(response)["error"] == "Missing required field: slug"

    def test_validate_slug_returns_the_service_verdict(self, client, tenant_admin_auth):
        slug_service = MagicMock()
        slug_service.validate_slug.return_value = {"valid": False, "error": "taken"}
        with patch(
            "routes.landing_page_routes._get_slug_service", return_value=slug_service
        ):
            response = client.post(
                "/api/landing/slug/validate",
                headers=tenant_admin_auth,
                json={"slug": "taken"},
            )
        assert response.status_code == 200
        assert _body(response)["valid"] is False
        slug_service.validate_slug.assert_called_once_with(
            "taken", current_administration="test-tenant"
        )

    def test_get_slug_service_failure_returns_the_error_envelope(
        self, client, tenant_admin_auth
    ):
        with patch(
            "routes.landing_page_routes._get_slug_service",
            side_effect=RuntimeError("boom: internal-detail"),
        ):
            response = client.get("/api/landing/slug", headers=tenant_admin_auth)
        assert response.status_code == 500
        body = _body(response)
        assert body["success"] is False
        assert body["error"] == "Error getting slug"
        assert body["error_id"]
        assert "internal-detail" not in response.data.decode()


class TestDomainEndpoints:
    def test_get_domains_returns_the_domain_state(self, client, tenant_admin_auth):
        service = MagicMock()
        service.get_domains.return_value = {
            "jabaki_enabled": True,
            "custom_domain": None,
        }
        with patch(
            "routes.landing_page_routes._get_domain_service", return_value=service
        ):
            response = client.get("/api/landing/domains", headers=tenant_admin_auth)
        assert response.status_code == 200
        body = _body(response)
        assert body["success"] is True
        assert body["data"]["jabaki_enabled"] is True
        service.get_domains.assert_called_once_with("test-tenant")

    def test_register_custom_domain_rejects_a_missing_domain(
        self, client, tenant_admin_auth
    ):
        response = client.post(
            "/api/landing/domains/custom", headers=tenant_admin_auth, json={}
        )
        assert response.status_code == 400
        assert _body(response)["error"] == "Missing required field: domain"

    def test_get_domains_service_failure_returns_the_error_envelope(
        self, client, tenant_admin_auth
    ):
        with patch(
            "routes.landing_page_routes._get_domain_service",
            side_effect=RuntimeError("db down: internal-detail"),
        ):
            response = client.get("/api/landing/domains", headers=tenant_admin_auth)
        assert response.status_code == 500
        body = _body(response)
        assert body["success"] is False
        assert body["error"] == "Error getting domains"
        assert body["error_id"]
        assert "internal-detail" not in response.data.decode()


class TestBrandingEndpoints:
    @staticmethod
    def _param_service():
        service = MagicMock()
        service.get_param.side_effect = lambda namespace, key, tenant=None: {
            "company_name": "Acme Rentals",
            "social_links": '{"instagram": "acme"}',
            "show_share_buttons": "true",
            "theme": '{"preset": "modern"}',
        }.get(key)
        return service

    def test_get_branding_returns_normalized_settings(self, client, tenant_admin_auth):
        with patch(
            "routes.landing_page_routes._get_parameter_service",
            return_value=self._param_service(),
        ):
            response = client.get("/api/landing/branding", headers=tenant_admin_auth)
        assert response.status_code == 200
        body = _body(response)
        assert body["success"] is True
        assert body["data"]["company_name"] == "Acme Rentals"
        assert body["data"]["social_links"] == {"instagram": "acme"}
        assert body["data"]["show_share_buttons"] is True
        assert body["data"]["theme"]["preset"] == "modern"

    def test_save_branding_writes_each_supplied_field(self, client, tenant_admin_auth):
        service = self._param_service()
        with patch(
            "routes.landing_page_routes._get_parameter_service", return_value=service
        ):
            response = client.put(
                "/api/landing/branding",
                headers=tenant_admin_auth,
                json={"company_name": "Acme", "show_share_buttons": True},
            )
        assert response.status_code == 200
        assert _body(response)["message"] == "Settings saved successfully"
        saved_keys = [call.kwargs["key"] for call in service.set_param.call_args_list]
        assert saved_keys == ["company_name", "show_share_buttons"]
        assert all(
            call.kwargs["scope_id"] == "test-tenant"
            for call in service.set_param.call_args_list
        )

    def test_save_branding_without_data_returns_400(self, client, tenant_admin_auth):
        response = client.put(
            "/api/landing/branding", headers=tenant_admin_auth, json={}
        )
        assert response.status_code == 400
        assert _body(response)["error"] == "No data provided"

    def test_get_branding_service_failure_returns_the_error_envelope(
        self, client, tenant_admin_auth
    ):
        with patch(
            "routes.landing_page_routes._get_parameter_service",
            side_effect=RuntimeError("params down: internal-detail"),
        ):
            response = client.get("/api/landing/branding", headers=tenant_admin_auth)
        assert response.status_code == 500
        body = _body(response)
        assert body["success"] is False
        assert body["error"] == "Error loading branding settings"
        assert body["error_id"]
        assert "internal-detail" not in response.data.decode()


class TestVersionEndpoints:
    @staticmethod
    def _slug_service(slug="test-tenant"):
        service = MagicMock()
        service.get_slug.return_value = slug
        return service

    def test_list_versions_returns_the_page_versions(self, client, tenant_admin_auth):
        page_service = MagicMock()
        page_service.list_versions.return_value = [{"version": 2}, {"version": 1}]
        with (
            patch(
                "routes.landing_page_routes._get_slug_service",
                return_value=self._slug_service(),
            ),
            patch(
                "routes.landing_page_routes._get_landing_page_service",
                return_value=page_service,
            ),
        ):
            response = client.get("/api/landing/versions", headers=tenant_admin_auth)
        assert response.status_code == 200
        assert _body(response)["data"][0]["version"] == 2
        page_service.list_versions.assert_called_once_with("test-tenant")

    def test_delete_version_absent_returns_404(self, client, tenant_admin_auth):
        page_service = MagicMock()
        page_service.get_version.return_value = None
        with (
            patch(
                "routes.landing_page_routes._get_slug_service",
                return_value=self._slug_service(),
            ),
            patch(
                "routes.landing_page_routes._get_landing_page_service",
                return_value=page_service,
            ),
        ):
            response = client.delete(
                "/api/landing/version/3", headers=tenant_admin_auth
            )
        assert response.status_code == 404
        assert _body(response)["error"] == "Version 3 not found"

    def test_publish_returns_the_new_version_and_records_an_audit_event(
        self, client, tenant_admin_auth
    ):
        publish_service = MagicMock()
        publish_service.publish.return_value = {
            "success": True,
            "version": 6,
            "published_at": "2026-12-02T10:00:00Z",
            "public_url": "/p/test-tenant",
        }
        with (
            patch(
                "routes.landing_page_routes._get_publish_service",
                return_value=publish_service,
            ),
            patch("routes.landing_page_routes._record_audit_event") as mock_audit,
        ):
            response = client.post("/api/landing/publish", headers=tenant_admin_auth)
        assert response.status_code == 200
        body = _body(response)
        assert body["success"] is True
        assert body["version"] == 6
        publish_service.publish.assert_called_once_with(
            "test-tenant", published_by="admin@example.com"
        )
        assert mock_audit.call_args.kwargs["action"] == "publish"

    def test_unpublish_failure_returns_400_with_the_service_result(
        self, client, tenant_admin_auth
    ):
        publish_service = MagicMock()
        publish_service.unpublish.return_value = {
            "success": False,
            "error": "Nothing published",
        }
        with patch(
            "routes.landing_page_routes._get_publish_service",
            return_value=publish_service,
        ):
            response = client.post("/api/landing/unpublish", headers=tenant_admin_auth)
        assert response.status_code == 400
        assert _body(response)["error"] == "Nothing published"

    def test_list_versions_service_failure_returns_the_error_envelope(
        self, client, tenant_admin_auth
    ):
        with patch(
            "routes.landing_page_routes._get_slug_service",
            side_effect=RuntimeError("dynamo down: internal-detail"),
        ):
            response = client.get("/api/landing/versions", headers=tenant_admin_auth)
        assert response.status_code == 500
        body = _body(response)
        assert body["success"] is False
        assert body["error"] == "Error listing versions"
        assert body["error_id"]
        assert "internal-detail" not in response.data.decode()
