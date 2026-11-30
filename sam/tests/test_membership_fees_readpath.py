"""spec 50 - memberships — the fee catalog on the member READ path (Task 5.2; R12.11).

The derived ``membership_fee`` field needs the tenant fee catalog, loaded ONCE per read call
(not per member). Covers: ``list_members`` / ``get_member`` enrich the fee; ONE catalog read for N
members (no per-member read); a service without a provider simply omits the field; a deny-by-default
scope short-circuits before any catalog read. No AWS (fake repo + fake fee provider).
"""

import os
import sys
from decimal import Decimal

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sam.members.domain.membership_service import MembershipService  # noqa: E402

D = Decimal
TENANT = "h-dcn"
ALL = {"region": ["*"]}


def _catalog():
    # A WIDE period so the test is independent of "today". Members joined in 1990 are EXISTING
    # members → fee = the current period's fee_per_period (no proration) = 77.90.
    return {
        "currency": "EUR",
        "rounding": "HALF_UP",
        "fees": {
            "gewoon_lid": {
                "registration_fee": D("0.00"),
                "periods": [
                    {
                        "period": "wide",
                        "fee_per_period": D("77.90"),
                        "start_date": "2000-01-01",
                        "end_date": "2099-12-31",
                        "split_type": "monthly",
                    }
                ],
            }
        },
    }


def _member(mid):
    return {
        "member_id": mid,
        "region": "Noord Holland",
        "membership": {"membership_type": "gewoon_lid", "joined_date": "1990-01-01"},
        "personal": {"first_name": f"P{mid}", "last_name": "Test"},
    }


class FakeRepo:
    def __init__(self, members):
        self._members = members
        self.list_calls = 0

    def list_members(self, tenant_id, filters=None):
        self.list_calls += 1
        return list(self._members)

    def get_member(self, tenant_id, member_id):
        for m in self._members:
            if m.get("member_id") == member_id:
                return m
        return None


class FakeFees:
    def __init__(self, catalog):
        self._catalog = catalog
        self.calls = 0

    def get_membership_fees(self, tenant_id):
        self.calls += 1
        return self._catalog


class TestReadPath:
    def test_list_members_enriches_fee_with_one_catalog_read(self):
        members = [_member("m1"), _member("m2"), _member("m3")]
        fees = FakeFees(_catalog())
        service = MembershipService(
            repository=FakeRepo(members), membership_fees_provider=fees
        )
        rows = service.list_members(TENANT, ALL)
        assert len(rows) == 3
        assert all(r["membership"]["membership_fee"] == "€ 77.90" for r in rows)
        assert (
            fees.calls == 1
        )  # ONE catalog read for the whole batch (no per-member read)

    def test_get_member_enriches_fee(self):
        fees = FakeFees(_catalog())
        service = MembershipService(
            repository=FakeRepo([_member("m1")]), membership_fees_provider=fees
        )
        r = service.get_member(TENANT, "m1", ALL)
        assert r["membership"]["membership_fee"] == "€ 77.90"
        assert fees.calls == 1

    def test_no_provider_omits_fee(self):
        service = MembershipService(repository=FakeRepo([_member("m1")]))
        rows = service.list_members(TENANT, ALL)
        assert "membership_fee" not in rows[0]["membership"]

    def test_deny_scope_short_circuits_before_catalog_read(self):
        fees = FakeFees(_catalog())
        service = MembershipService(
            repository=FakeRepo([_member("m1")]), membership_fees_provider=fees
        )
        assert service.list_members(TENANT, {}) == []
        assert fees.calls == 0  # deny-by-default: no catalog read at all
