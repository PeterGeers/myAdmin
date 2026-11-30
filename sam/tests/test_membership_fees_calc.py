"""spec 50 - memberships — fee-calculation helper tests (Task 3.2; R4/R5).

Covers :mod:`sam.members.domain.membership_fees`: the R4.7 worked-example matrix, the HALF_UP-vs-
HALF_EVEN proof case (29.33 vs 29.32), ``split_type="none"``, the tenure rule (new member joining in
the current period → prorated + registration; existing member → current period price, no
registration), the season shape (250 × 9/11), and the month math. Pure functions — no AWS.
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

from sam.members.domain.membership_fees import (  # noqa: E402
    compute_member_fee,
    months_active,
    months_in_period,
    resolve_price_period,
    start_rate,
)

D = Decimal


def _entry(
    fee="77.90", reg="12.00", start="2026-01-01", end="2026-12-31", split="monthly"
):
    return {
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


class TestStartRateMatrix:
    @pytest.mark.parametrize(
        "fee,active,total,reg,expected",
        [
            ("77.90", 8, 12, "12.00", "63.93"),
            ("23.10", 9, 12, "12.00", "29.33"),
            ("77.90", 7, 12, "12.00", "57.44"),
            ("23.10", 4, 12, "12.00", "19.70"),
        ],
    )
    def test_monthly_matrix(self, fee, active, total, reg, expected):
        assert start_rate(fee, active, total, reg, "monthly") == D(expected)

    def test_none_split_is_full_fee_plus_registration(self):
        assert start_rate("50.00", 4, 12, "0.00", "none") == D("50.00")
        assert start_rate("0.00", 6, 12, "0.00", "none") == D("0.00")

    def test_half_up_vs_half_even(self):
        # 23.10 * 9 / 12 = 17.325 → HALF_UP 17.33 (+12 = 29.33); HALF_EVEN 17.32 (+12 = 29.32)
        assert start_rate("23.10", 9, 12, "12.00", "monthly", rounding="HALF_UP") == D(
            "29.33"
        )
        assert start_rate(
            "23.10", 9, 12, "12.00", "monthly", rounding="HALF_EVEN"
        ) == D("29.32")


class TestMemberFee:
    def test_new_member_mid_period_prorated_plus_registration(self):
        # joined May (index 5), ref June → months_active 8 → 77.90×8/12 + 12 = 63.93
        assert compute_member_fee(_entry(), "2026-05-01", "2026-06-15") == D("63.93")

    def test_existing_member_is_current_period_fee_no_registration(self):
        assert compute_member_fee(_entry(), "2020-01-01", "2026-06-15") == D("77.90")

    def test_future_join_is_none(self):
        assert compute_member_fee(_entry(), "2027-01-01", "2026-06-15") is None

    def test_no_covering_period_is_none(self):
        assert compute_member_fee(_entry(), "2026-05-01", "2030-01-01") is None

    def test_missing_fee_entry_is_none(self):
        assert compute_member_fee(None, "2026-05-01", "2026-06-15") is None

    def test_season_new_member(self):
        entry = _entry(fee="250.00", reg="0.00", start="2026-08-01", end="2027-06-30")
        # October join: months_active 9 of 11 → 250×9/11 = 204.5454… → 204.55
        assert compute_member_fee(entry, "2026-10-01", "2026-10-15") == D("204.55")

    def test_season_existing_member(self):
        entry = _entry(fee="250.00", reg="0.00", start="2026-08-01", end="2027-06-30")
        assert compute_member_fee(entry, "2025-01-01", "2026-10-15") == D("250.00")

    def test_none_split_new_member_full_fee(self):
        entry = _entry(fee="50.00", reg="0.00", split="none")
        assert compute_member_fee(entry, "2026-05-01", "2026-06-15") == D("50.00")

    def test_resolve_price_period(self):
        assert resolve_price_period(_entry(), "2026-06-15") == D("77.90")
        assert resolve_price_period(_entry(), "2030-01-01") is None


class TestMonthMath:
    def test_months_in_period(self):
        assert months_in_period(_dt.date(2026, 1, 1), _dt.date(2026, 12, 31)) == 12
        assert months_in_period(_dt.date(2026, 8, 1), _dt.date(2027, 6, 30)) == 11

    def test_months_active_counts_join_month_as_full(self):
        assert (
            months_active(
                _dt.date(2026, 1, 1), _dt.date(2026, 12, 31), _dt.date(2026, 5, 1)
            )
            == 8
        )
        assert (
            months_active(
                _dt.date(2026, 8, 1), _dt.date(2027, 6, 30), _dt.date(2026, 10, 1)
            )
            == 9
        )
