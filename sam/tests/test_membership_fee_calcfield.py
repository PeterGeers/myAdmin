"""spec 50 - memberships — the derived ``membership_fee`` calculated field (Task 4.4; R12).

The fee field is a context-aware calculated field: it needs the tenant's ``config#membership_fees``
catalog (not part of the member record), passed via ``context["fee_catalog"]``. Covers the registry
entry, the derivation (new vs existing member, currency formatting), the empty/degrade posture, and
``compute_calculated_fields(record, context)``. Pure — no AWS.
"""

import datetime as _dt
import os
import sys
from decimal import Decimal

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sam.members.domain.calculated_fields import (  # noqa: E402
    calculated_field_by_key,
    compute_calculated_fields,
)

D = Decimal
TODAY = _dt.date(2026, 6, 15)


def _catalog(
    currency="EUR",
    fee="77.90",
    reg="12.00",
    start="2026-01-01",
    end="2026-12-31",
    split="monthly",
    type_code="gewoon_lid",
):
    return {
        "currency": currency,
        "rounding": "HALF_UP",
        "fees": {
            type_code: {
                "registration_fee": D(reg),
                "periods": [
                    {
                        "period": "2026",
                        "fee_per_period": D(fee),
                        "start_date": start,
                        "end_date": end,
                        "split_type": split,
                    }
                ],
            }
        },
    }


def _field():
    f = calculated_field_by_key("membership.membership_fee")
    assert f is not None, "membership_fee must be registered"
    return f


def _rec(type_code="gewoon_lid", joined="2026-05-01"):
    return {"membership": {"membership_type": type_code, "joined_date": joined}}


class TestRegistry:
    def test_registered_with_inputs_and_context_compute(self):
        f = _field()
        assert f.key == "membership_fee"
        assert f.group.value == "membership"
        assert f.functional_group == "membership"
        assert f.inputs == ("membership.membership_type", "membership.joined_date")
        assert f.compute is None and f.context_compute is not None


class TestDerivation:
    def test_new_member_in_current_period(self):
        # joined May → months_active 8 → 77.90×8/12 + 12 = 63.93
        out = _field().evaluate(_rec(), {"fee_catalog": _catalog(), "today": TODAY})
        assert out == "€ 63.93"

    def test_existing_member_shows_current_period_fee(self):
        out = _field().evaluate(
            _rec(joined="2020-01-01"), {"fee_catalog": _catalog(), "today": TODAY}
        )
        assert out == "€ 77.90"

    def test_no_catalog_is_none(self):
        assert _field().evaluate(_rec(), {"today": TODAY}) is None

    def test_unknown_type_is_none(self):
        out = _field().evaluate(
            _rec(type_code="ghost"), {"fee_catalog": _catalog(), "today": TODAY}
        )
        assert out is None

    def test_missing_type_is_none(self):
        rec = {"membership": {"joined_date": "2026-05-01"}}
        assert (
            _field().evaluate(rec, {"fee_catalog": _catalog(), "today": TODAY}) is None
        )

    def test_missing_joined_date_is_none(self):
        rec = {"membership": {"membership_type": "gewoon_lid"}}
        assert (
            _field().evaluate(rec, {"fee_catalog": _catalog(), "today": TODAY}) is None
        )

    def test_non_eur_currency_uses_code(self):
        out = _field().evaluate(
            _rec(joined="2020-01-01"),
            {"fee_catalog": _catalog(currency="CHF"), "today": TODAY},
        )
        assert out == "CHF 77.90"

    def test_compute_all_includes_fee_with_context(self):
        result = compute_calculated_fields(
            _rec(), {"fee_catalog": _catalog(), "today": TODAY}
        )
        assert result["membership.membership_fee"] == "€ 63.93"

    def test_compute_all_without_context_fee_is_none(self):
        result = compute_calculated_fields(_rec())
        assert result["membership.membership_fee"] is None
        # record-pure fields still resolve without context.
        assert result["membership.years_member"] is not None
