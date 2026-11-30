"""Fee-calculation helpers for the Members derived fee field (spec 50 - memberships, R4/R5).

PURE + storage-agnostic + tenant-agnostic. Given a membership TYPE's fee entry (from the tenant's
``config#membership_fees`` catalog) and a member's join date, compute the fee the derived
``membership_fee`` calculated field shows (R12).

Tenure rule (R5.3): a member who joined **in the current period** → that period's start-date-based
rate (prorated for ``split_type="monthly"``, full for ``"none"``) **+ registration_fee** (R4.2/R4.3);
an **existing** member (joined **before** the current period) → the **current** period's
``price_period``, **no** proration, **no** registration (R4.4). "Current period" = the ``periods[]``
entry whose ``[start_date, end_date]`` contains the ``reference_date`` (typically "today").

Money (R4.5): ``Decimal`` throughout (never ``float``); MULTIPLY before you DIVIDE; quantize to
``0.01`` with the catalog ``rounding`` token (default ``HALF_UP`` — HALF_EVEN would give 29.32 where
HALF_UP gives 29.33, the R4.7 proof case). No I/O — the caller loads the catalog.
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Mapping, Sequence
from decimal import (
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Decimal,
    InvalidOperation,
)

__all__ = [
    "compute_member_fee",
    "months_active",
    "months_in_period",
    "period_containing",
    "resolve_price_period",
    "start_rate",
]

#: Money quantum (2 decimal places) for all fee math.
_QUANTUM = Decimal("0.01")
#: Catalog ``rounding`` token → Python decimal rounding mode (R4.6). Default ``HALF_UP``.
_ROUNDING_MODES = {
    "HALF_UP": ROUND_HALF_UP,
    "HALF_DOWN": ROUND_HALF_DOWN,
    "HALF_EVEN": ROUND_HALF_EVEN,
}


def _rounding_mode(token) -> str:
    return _ROUNDING_MODES.get(token, ROUND_HALF_UP)


def _quantize(value: Decimal, rounding: str = "HALF_UP") -> Decimal:
    return value.quantize(_QUANTUM, rounding=_rounding_mode(rounding))


def _coerce_date(raw) -> _dt.date | None:
    """Coerce a ``date`` / ``datetime`` / ISO-8601 ``YYYY-MM-DD`` string to a ``date``, else None."""
    if isinstance(raw, _dt.datetime):
        return raw.date()
    if isinstance(raw, _dt.date):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return _dt.date.fromisoformat(raw.strip()[:10])
        except ValueError:
            return None
    return None


def _to_decimal(raw) -> Decimal | None:
    """Coerce a stored money value to ``Decimal`` (never ``float``), or ``None`` when unusable."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, (int, float, str)):
        try:
            return Decimal(str(raw))
        except (InvalidOperation, ValueError):
            return None
    return None


def months_in_period(start: _dt.date, end: _dt.date) -> int:
    """Full months in the period (whole-month aligned), e.g. Jan–Dec = 12, Aug–Jun = 11."""
    return (end.year - start.year) * 12 + (end.month - start.month) + 1


def months_active(start: _dt.date, end: _dt.date, joined: _dt.date) -> int:
    """Months from the join month through the period end; the **join month counts as full** (R4.1)."""
    total = months_in_period(start, end)
    join_index = (joined.year - start.year) * 12 + (joined.month - start.month) + 1
    return total - (join_index - 1)


def period_containing(
    periods: Sequence[Mapping] | None, reference_date
) -> Mapping | None:
    """Return the ``periods[]`` entry whose ``[start_date, end_date]`` contains ``reference_date``."""
    ref = _coerce_date(reference_date)
    if ref is None:
        return None
    for period in periods or ():
        if not isinstance(period, Mapping):
            continue
        start = _coerce_date(period.get("start_date"))
        end = _coerce_date(period.get("end_date"))
        if start is None or end is None:
            continue
        if start <= ref <= end:
            return period
    return None


def resolve_price_period(
    fee_entry: Mapping | None, reference_date, *, rounding: str = "HALF_UP"
) -> Decimal | None:
    """Return the CURRENT period's ``price_period`` (``fee_per_period``) for a type, or None.

    The value shown for an **existing** member (R5.3/R4.4): the period covering ``reference_date``,
    with no proration and no registration.
    """
    if not isinstance(fee_entry, Mapping):
        return None
    current = period_containing(fee_entry.get("periods"), reference_date)
    if current is None:
        return None
    fee = _to_decimal(current.get("fee_per_period"))
    return _quantize(fee, rounding) if fee is not None else None


def start_rate(
    fee_per_period,
    months_active_count: int,
    months_in_period_count: int,
    registration_fee,
    split_type: str,
    rounding: str = "HALF_UP",
) -> Decimal | None:
    """The START RATE for a NEW member joining in the current period (R4.2/R4.3).

    - ``split_type == "none"``  → full ``fee_per_period + registration_fee`` (no proration).
    - ``split_type == "monthly"`` → ``HALF_UP(fee_per_period * months_active / months_in_period)
      + registration_fee`` — MULTIPLY before DIVIDE, then quantize (R4.5).
    """
    fee = _to_decimal(fee_per_period)
    if fee is None:
        return None
    reg = _to_decimal(registration_fee) or Decimal("0")
    if split_type == "none":
        return _quantize(fee + reg, rounding)
    if not months_in_period_count or months_in_period_count <= 0:
        return None
    active = max(int(months_active_count), 0)
    if active <= 0:
        return None
    prorated = _quantize(
        fee * Decimal(active) / Decimal(int(months_in_period_count)), rounding
    )
    return _quantize(prorated + reg, rounding)


def compute_member_fee(
    fee_entry: Mapping | None,
    joined_date,
    reference_date,
    *,
    rounding: str = "HALF_UP",
) -> Decimal | None:
    """Compute the fee a member's derived ``membership_fee`` field shows (R4/R5/R12).

    - **New member joining in the current period** → :func:`start_rate` (prorated + registration).
    - **Existing member** (joined before the current period) → the current period's
      ``price_period``, no proration, no registration (R4.4/R5.3).
    - No covering period / no usable fee / future join → ``None`` (the field is simply not shown).
    """
    if not isinstance(fee_entry, Mapping):
        return None
    current = period_containing(fee_entry.get("periods"), reference_date)
    if current is None:
        return None
    fee = _to_decimal(current.get("fee_per_period"))
    if fee is None:
        return None
    joined = _coerce_date(joined_date)
    cur_start = _coerce_date(current.get("start_date"))
    cur_end = _coerce_date(current.get("end_date"))
    if joined is None or cur_start is None or cur_end is None:
        return None
    if joined > cur_end:
        return None  # future join — nothing due in the current period
    if joined >= cur_start:
        # New member joining in the current period → start-date-based rate + registration.
        reg = _to_decimal(fee_entry.get("registration_fee")) or Decimal("0")
        return start_rate(
            fee,
            months_active(cur_start, cur_end, joined),
            months_in_period(cur_start, cur_end),
            reg,
            current.get("split_type", "none"),
            rounding,
        )
    # Existing member (joined before the current period) → current period price, no proration/reg.
    return _quantize(fee, rounding)
