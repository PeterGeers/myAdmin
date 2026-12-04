"""API tests for the media-asset MAINTENANCE endpoints (code-quality 2026-12-03 task 10).

``routes/media_asset_routes/admin_maintenance_endpoints.py`` had no path-level test for
``GET /unregistered``, ``POST /delete-unregistered`` and ``POST /import`` (name-level gap =
real gap here). These are ``storage_manage`` surfaces that read/delete S3 objects, so the
contract worth pinning is: the tenant-scoping decisions, the validation errors, and the
failure mapping (500 envelope / 501 not-implemented) — not the S3 plumbing itself.
"""

from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def asset_auth():
    """Administrators carries the wildcard, so storage_manage passes."""
    with (
        patch("auth.cognito_utils.extract_user_credentials") as mock_creds,
        patch("auth.tenant_context.validate_tenant_access", return_value=(True, None)),
        patch("auth.tenant_context.get_user_tenants", return_value=["test-tenant"]),
        patch("auth.role_cache.get_tenant_roles", return_value=["Administrators"]),
    ):
        mock_creds.return_value = ("test@example.com", ["Administrators"], None)
        yield {
            "Authorization": "Bearer test-token",
            "X-Tenant": "test-tenant",
        }


def _service(return_value=None, side_effect=None):
    svc = MagicMock()
    if return_value is not None:
        svc.get_unregistered_objects.return_value = return_value
        svc.delete_unregistered_objects.return_value = return_value
        svc.import_legacy_assets.return_value = return_value
    if side_effect is not None:
        svc.get_unregistered_objects.side_effect = side_effect
        svc.delete_unregistered_objects.side_effect = side_effect
        svc.import_legacy_assets.side_effect = side_effect
    return svc


class TestUnregisteredObjects:
    def test_lists_unregistered_objects(self, client, asset_auth):
        payload = {
            "success": True,
            "data": [{"s3_key": "test-tenant/invoices/x.pdf", "size": 10}],
        }
        with patch(
            "routes.media_asset_routes._get_service", return_value=_service(payload)
        ):
            response = client.get("/api/media-assets/unregistered", headers=asset_auth)

        assert response.status_code == 200
        assert response.get_json()["data"][0]["s3_key"].startswith("test-tenant/")

    def test_service_failure_is_a_500_envelope(self, client, asset_auth):
        with patch(
            "routes.media_asset_routes._get_service",
            return_value=_service(side_effect=RuntimeError("s3 down")),
        ):
            response = client.get("/api/media-assets/unregistered", headers=asset_auth)

        assert response.status_code == 500
        body = response.get_json()
        assert body["success"] is False
        assert "error_id" in body
        # The internal message never reaches the client (steering 30).
        assert "s3 down" not in body["error"]


class TestDeleteUnregistered:
    def test_requires_a_body(self, client, asset_auth):
        response = client.post(
            "/api/media-assets/delete-unregistered", headers=asset_auth
        )
        assert response.status_code == 400
        assert "body" in response.get_json()["error"].lower()

    def test_requires_an_s3_keys_list(self, client, asset_auth):
        response = client.post(
            "/api/media-assets/delete-unregistered",
            json={"s3_keys": "not-a-list"},
            headers=asset_auth,
        )
        assert response.status_code == 400
        assert "s3_keys" in response.get_json()["error"]

    def test_deletes_and_passes_the_operator(self, client, asset_auth):
        svc = _service({"success": True, "deleted": 2, "skipped": 0})
        with patch("routes.media_asset_routes._get_service", return_value=svc):
            response = client.post(
                "/api/media-assets/delete-unregistered",
                json={"s3_keys": ["test-tenant/invoices/a.pdf"]},
                headers=asset_auth,
            )

        assert response.status_code == 200
        assert response.get_json()["deleted"] == 2
        svc.delete_unregistered_objects.assert_called_once_with(
            "test-tenant", ["test-tenant/invoices/a.pdf"], operator="test@example.com"
        )

    def test_service_refusal_is_a_400(self, client, asset_auth):
        with patch(
            "routes.media_asset_routes._get_service",
            return_value=_service({"success": False, "error": "refused"}),
        ):
            response = client.post(
                "/api/media-assets/delete-unregistered",
                json={"s3_keys": ["k"]},
                headers=asset_auth,
            )
        assert response.status_code == 400


class TestImportAssets:
    def test_requires_a_body(self, client, asset_auth):
        response = client.post("/api/media-assets/import", headers=asset_auth)
        assert response.status_code == 400

    def test_requires_category_or_keys(self, client, asset_auth):
        response = client.post(
            "/api/media-assets/import", json={"unrelated": True}, headers=asset_auth
        )
        assert response.status_code == 400
        assert "category or s3_keys" in response.get_json()["error"]

    def test_key_outside_the_tenant_is_skipped_and_never_imported(
        self, client, asset_auth
    ):
        svc = _service({"success": True, "imported": 0, "skipped": 0})
        with patch("routes.media_asset_routes._get_service", return_value=svc):
            response = client.post(
                "/api/media-assets/import",
                json={"s3_keys": ["other-tenant/invoices/a.pdf"]},
                headers=asset_auth,
            )

        assert response.status_code == 200
        assert response.get_json() == {"success": True, "imported": 0, "skipped": 1}
        # Tenant isolation: the foreign key is never handed to the service.
        svc.import_legacy_assets.assert_not_called()

    def test_category_mode_imports(self, client, asset_auth):
        svc = _service({"success": True, "imported": 3, "skipped": 1})
        with patch("routes.media_asset_routes._get_service", return_value=svc):
            response = client.post(
                "/api/media-assets/import",
                json={"category": "invoices"},
                headers=asset_auth,
            )
        assert response.status_code == 200
        assert response.get_json()["imported"] == 3
        svc.import_legacy_assets.assert_called_once_with(
            tenant="test-tenant", category="invoices"
        )

    def test_not_implemented_maps_to_501(self, client, asset_auth):
        with patch(
            "routes.media_asset_routes._get_service",
            return_value=_service(side_effect=NotImplementedError()),
        ):
            response = client.post(
                "/api/media-assets/import",
                json={"category": "invoices"},
                headers=asset_auth,
            )
        assert response.status_code == 501
