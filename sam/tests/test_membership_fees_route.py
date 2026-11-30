"""spec 50 - memberships — GET /members/config/membership_fees (fee editor read; R14).

The TenantAdmin fee editor loads the SAME record the derived ``membership_fee`` field consumes.
Covers the route contract (GET, members:admin, literal path) and the dispatch seam (returns the
catalog, tenant-scoped) plus the service seam (no provider → ``{}``, empty-is-valid). No AWS.
"""

import os
import sys
from decimal import Decimal
from types import SimpleNamespace

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sam.members.domain.membership_service import MembershipService  # noqa: E402
from sam.members.handler._dispatch_config import dispatch_config  # noqa: E402
from sam.members.handler._routes_spec import CAP_MEMBERS_ADMIN  # noqa: E402
from sam.members.handler.routes import ROUTES  # noqa: E402

TENANT = "h-dcn"


def _fee_spec():
    return next(spec for spec in ROUTES if spec.name == "get_membership_fees")


def _ctx():
    return SimpleNamespace(
        tenant_id=TENANT, sub="user-1", allowed_scopes={"region": ["*"]}
    )


def _request():
    return SimpleNamespace(body=None, query={}, path_params={}, method="GET")


class FakeService:
    """Stands in for MembershipService; records the tenant it was asked about."""

    def __init__(self, catalog):
        self._catalog = catalog
        self.tenants: list[str] = []

    def get_membership_fees(self, tenant_id):
        self.tenants.append(tenant_id)
        return dict(self._catalog)


class FakeProvider:
    def __init__(self, catalog):
        self._catalog = catalog

    def get_membership_fees(self, tenant_id):
        return self._catalog


@pytest.mark.unit
class TestFeeCatalogRoute:
    def test_route_is_admin_gated_get_on_the_literal_path(self):
        spec = _fee_spec()
        assert getattr(spec.method, "value", spec.method) == "GET"
        assert spec.path == "/members/config/membership_fees"
        assert spec.capability == CAP_MEMBERS_ADMIN
        assert spec.self_service is False

    def test_dispatch_returns_the_reader_shaped_catalog(self):
        catalog = {
            "currency": "EUR",
            "rounding": "HALF_UP",
            "fees": {
                "gewoon_lid": {"registration_fee": Decimal("12.00"), "periods": []}
            },
        }
        out = dispatch_config(FakeService(catalog), _fee_spec(), _request(), _ctx())
        assert out["currency"] == "EUR"
        assert out["fees"]["gewoon_lid"]["registration_fee"] == Decimal("12.00")

    def test_dispatch_uses_the_verified_tenant(self):
        service = FakeService({})
        dispatch_config(service, _fee_spec(), _request(), _ctx())
        assert service.tenants == [TENANT]

    def test_service_without_a_provider_returns_empty(self):
        service = MembershipService.__new__(MembershipService)
        assert service.get_membership_fees(TENANT) == {}

    def test_service_with_a_provider_returns_the_catalog(self):
        service = MembershipService.__new__(MembershipService)
        service._membership_fees_provider = FakeProvider({"fees": {"erelid": {}}})
        assert service.get_membership_fees(TENANT) == {"fees": {"erelid": {}}}
