"""
S5c Task 1.5 — unit tests for the **calculated (derived) field** derivations (design C-FIELDS, R4.4).

A calculated field is derived, read-only, and NEVER stored — it is a pure function of the stored
fixed fields. These tests pin each derivation named in the design "Field classification table"
(design Data Models):

    display_name      ← first_name [+ name_infix] + last_name
    age               ← birth_date
    birthday          ← birth_date (MM-DD, year-independent)
    years_member      ← joined_date
    application_year  ← created_at (record creation year)

The contract every derivation shares (R4.4): a missing/blank input yields ``None`` (the field is
simply not shown) and NEVER raises. Edge cases covered: absent groups, blank/None inputs,
malformed dates, future dates (age/tenure can't be negative), leap-year birthday.

Validates: Requirements 4.4, 4.6, 4.7
"""

from __future__ import annotations

import datetime as _dt

import pytest

from sam.members.domain.calculated_fields import (
    CALCULATED_FIELDS,
    CalculatedField,
    _derive_age,
    _derive_application_year,
    _derive_birth_day,
    _derive_birth_month,
    _derive_birth_quarter,
    _derive_birth_year,
    _derive_birthday,
    _derive_display_name,
    _derive_scope_slug,
    _derive_years_member,
    build_calc_context,
    calculated_field_by_key,
    compute_calculated_fields,
    enrich_record,
)
from sam.members.domain.fixed_fields import FieldGroup, FieldType
from sam.members.domain.scope_dimensions import ScopeConfig, ScopeDimension

# A fixed reference "today" so age/years_member are deterministic regardless of the run date.
_TODAY = _dt.date(2025, 6, 15)


def _record(**groups) -> dict:
    """A member record with the given ``personal`` / ``membership`` sub-mappings."""
    rec: dict = {}
    if "personal" in groups:
        rec["personal"] = groups["personal"]
    if "membership" in groups:
        rec["membership"] = groups["membership"]
    return rec


# ── Registry shape ─────────────────────────────────────────────────────────────────────


def test_calculated_registry_covers_the_derived_fields():
    keys = {c.key for c in CALCULATED_FIELDS}
    assert keys == {
        "display_name",
        "age",
        "birthday",
        "birth_day",
        "birth_month",
        "birth_year",
        "birth_quarter",
        "years_member",
        "application_year",
        "membership_fee",
        "scope_slug",  # spec 21: derived from the scope dimension's bound field
    }


def test_every_calculated_field_declares_inputs_and_is_computable():
    for c in CALCULATED_FIELDS:
        assert isinstance(c, CalculatedField)
        assert c.inputs, f"{c.key} must declare its inputs for traceability"
        assert c.compute is not None or c.context_compute is not None, (
            f"{c.key} must have a derivation"
        )


def test_years_member_declares_every_derivation_input():
    # The registry dependency set is the traceability contract: tenure derives from the current
    # period's join date PLUS the admin-entered prior years.
    calc = calculated_field_by_key("membership.years_member")
    assert calc is not None
    assert calc.inputs == ("membership.joined_date", "membership.previous_years")


def test_calculated_field_by_key_round_trips_and_misses_gracefully():
    for c in CALCULATED_FIELDS:
        assert calculated_field_by_key(c.dotted_key()) is c
    assert calculated_field_by_key("personal.nope") is None


# ── display_name ─────────────────────────────────────────────────────────────────────


def test_display_name_joins_first_infix_last():
    rec = _record(
        personal={"first_name": "Jan", "name_infix": "de", "last_name": "Vries"}
    )
    assert _derive_display_name(rec) == "Jan de Vries"


def test_display_name_omits_blank_infix():
    rec = _record(
        personal={"first_name": "Jan", "name_infix": "", "last_name": "Jansen"}
    )
    assert _derive_display_name(rec) == "Jan Jansen"


def test_display_name_without_infix_key():
    rec = _record(personal={"first_name": "Anna", "last_name": "Bakker"})
    assert _derive_display_name(rec) == "Anna Bakker"


def test_display_name_only_first_name():
    assert _derive_display_name(_record(personal={"first_name": "Sam"})) == "Sam"


@pytest.mark.parametrize(
    "personal",
    [
        {},  # empty personal group
        {"first_name": "", "last_name": ""},  # all blank
        {"first_name": "   "},  # whitespace only
    ],
)
def test_display_name_missing_or_blank_inputs_return_none(personal):
    assert _derive_display_name(_record(personal=personal)) is None


def test_display_name_missing_group_returns_none():
    assert _derive_display_name({}) is None


# ── age ────────────────────────────────────────────────────────────────────────────────


def test_age_before_birthday_this_year():
    # Born 1980-12-31; on 2025-06-15 the birthday has not occurred yet this year → 44.
    rec = _record(personal={"birth_date": "1980-12-31"})
    assert _derive_age(rec, today=_TODAY) == 44


def test_age_after_birthday_this_year():
    # Born 1980-01-01; birthday already passed → 45.
    rec = _record(personal={"birth_date": "1980-01-01"})
    assert _derive_age(rec, today=_TODAY) == 45


def test_age_on_exact_birthday():
    rec = _record(personal={"birth_date": "2000-06-15"})
    assert _derive_age(rec, today=_TODAY) == 25


def test_age_future_birth_date_is_none_never_negative():
    rec = _record(personal={"birth_date": "2030-01-01"})
    assert _derive_age(rec, today=_TODAY) is None


@pytest.mark.parametrize("bad", [None, "", "   ", "not-a-date", "2020-13-40", {}])
def test_age_missing_or_malformed_returns_none(bad):
    rec = _record(personal={} if bad == {} else {"birth_date": bad})
    assert _derive_age(rec, today=_TODAY) is None


def test_age_missing_group_returns_none():
    assert _derive_age({}, today=_TODAY) is None


def test_age_accepts_datetime_prefixed_string():
    rec = _record(personal={"birth_date": "1990-06-15T10:00:00"})
    assert _derive_age(rec, today=_TODAY) == 35


# ── birthday (MM-DD) ─────────────────────────────────────────────────────────────────


def test_birthday_formats_month_day():
    rec = _record(personal={"birth_date": "1980-05-04"})
    assert _derive_birthday(rec) == "05-04"


def test_birthday_leap_day():
    rec = _record(personal={"birth_date": "2000-02-29"})
    assert _derive_birthday(rec) == "02-29"


def test_birthday_single_digit_zero_padded():
    rec = _record(personal={"birth_date": "1999-01-09"})
    assert _derive_birthday(rec) == "01-09"


@pytest.mark.parametrize("bad", [None, "", "garbage", "2020-02-30"])
def test_birthday_missing_or_malformed_returns_none(bad):
    assert _derive_birthday(_record(personal={"birth_date": bad})) is None


def test_birthday_missing_group_returns_none():
    assert _derive_birthday({}) is None


# ── birth_day / birth_month / birth_year / birth_quarter (D4, R3.1) ────────────────────


def test_birth_day_returns_day_of_month():
    # Zero-padded so a substring filter for "04" never matches 14/24 (findings).
    rec = _record(personal={"birth_date": "1980-05-04"})
    assert _derive_birth_day(rec) == "04"


def test_birth_day_end_of_month():
    rec = _record(personal={"birth_date": "1999-12-31"})
    assert _derive_birth_day(rec) == "31"


def test_birth_month_returns_month():
    # Zero-padded so a substring filter for "05" never matches 15/05-vs-5 ambiguity (findings).
    rec = _record(personal={"birth_date": "1980-05-04"})
    assert _derive_birth_month(rec) == "05"


def test_birth_month_december():
    rec = _record(personal={"birth_date": "1999-12-31"})
    assert _derive_birth_month(rec) == "12"


def test_birth_day_and_month_are_two_char_zero_padded():
    # Regression (findings): single-digit day/month must be zero-padded so a substring
    # column filter is unambiguous (filtering "01" must not also match 10/11/21/31).
    jan_sep = _record(personal={"birth_date": "1966-09-01"})
    assert _derive_birth_day(jan_sep) == "01"
    assert _derive_birth_month(jan_sep) == "09"
    assert len(_derive_birth_day(jan_sep)) == 2
    assert len(_derive_birth_month(jan_sep)) == 2


def test_birth_year_returns_full_year():
    rec = _record(personal={"birth_date": "1980-05-04"})
    assert _derive_birth_year(rec) == "1980"


@pytest.mark.parametrize(
    "birth_date,expected",
    [
        ("1980-01-15", "1"),  # Jan → Q1
        ("1980-03-31", "1"),  # Mar → Q1
        ("1980-04-01", "2"),  # Apr → Q2
        ("1980-06-30", "2"),  # Jun → Q2
        ("1980-07-01", "3"),  # Jul → Q3
        ("1980-09-30", "3"),  # Sep → Q3
        ("1980-10-01", "4"),  # Oct → Q4
        ("1980-12-31", "4"),  # Dec → Q4
    ],
)
def test_birth_quarter_maps_month_to_quarter(birth_date, expected):
    assert (
        _derive_birth_quarter(_record(personal={"birth_date": birth_date})) == expected
    )


def test_birth_fields_accept_datetime_prefixed_string():
    rec = _record(personal={"birth_date": "1990-08-15T10:00:00"})
    assert _derive_birth_day(rec) == "15"
    assert _derive_birth_month(rec) == "08"
    assert _derive_birth_year(rec) == "1990"
    assert _derive_birth_quarter(rec) == "3"


@pytest.mark.parametrize("bad", [None, "", "   ", "not-a-date", "2020-13-40", {}])
def test_birth_fields_missing_or_malformed_return_none(bad):
    rec = _record(personal={} if bad == {} else {"birth_date": bad})
    assert _derive_birth_day(rec) is None
    assert _derive_birth_month(rec) is None
    assert _derive_birth_year(rec) is None
    assert _derive_birth_quarter(rec) is None


def test_birth_fields_missing_group_return_none():
    assert _derive_birth_day({}) is None
    assert _derive_birth_month({}) is None
    assert _derive_birth_year({}) is None
    assert _derive_birth_quarter({}) is None


# ── years_member ──────────────────────────────────────────────────────────────────────


def test_years_member_is_current_year_minus_joined_year():
    # Joined 2020-12-01; on 2025-06-15 the tenure is the raw year difference 2025-2020 = 5.
    rec = _record(membership={"joined_date": "2020-12-01"})
    assert _derive_years_member(rec, today=_TODAY) == 5


def test_years_member_after_anniversary_this_year():
    rec = _record(membership={"joined_date": "2020-01-01"})
    assert _derive_years_member(rec, today=_TODAY) == 5


def test_years_member_same_year_join_is_zero():
    rec = _record(membership={"joined_date": "2025-01-01"})
    assert _derive_years_member(rec, today=_TODAY) == 0


def test_years_member_future_join_date_is_none():
    rec = _record(membership={"joined_date": "2030-01-01"})
    assert _derive_years_member(rec, today=_TODAY) is None


@pytest.mark.parametrize("bad", [None, "", "   ", "nope"])
def test_years_member_missing_or_malformed_returns_none(bad):
    assert (
        _derive_years_member(_record(membership={"joined_date": bad}), today=_TODAY)
        is None
    )


def test_years_member_missing_group_returns_none():
    assert _derive_years_member({}, today=_TODAY) is None


@pytest.mark.parametrize("prior", ["4", 4])
def test_years_member_adds_previous_years_to_current_tenure(prior):
    # Prior tenure is one admin-entered integer; stored legacy values may be text or int.
    rec = _record(membership={"joined_date": "2020-01-01", "previous_years": prior})
    assert _derive_years_member(rec, today=_TODAY) == 4 + 5


def test_years_member_zero_previous_years_keeps_current_tenure():
    rec = _record(membership={"joined_date": "2020-01-01", "previous_years": "0"})
    assert _derive_years_member(rec, today=_TODAY) == 5


def test_years_member_closed_period_freezes_at_leaving_date():
    # A closed membership with a leaving date freezes the period length; `today` must not be used.
    rec = _record(
        membership={
            "joined_date": "2015-05-01",
            "previous_years": "0",
            "status": "left",
            "leaving_date": "2021-06-30",
        }
    )
    assert _derive_years_member(rec, today=_TODAY) == 6


@pytest.mark.parametrize("bad_prior", [None, "", "   ", "-3", "abc", "1.5"])
def test_years_member_malformed_previous_years_reads_as_zero(bad_prior):
    # Read robustness: never a raise; absent/blank/invalid stored prior values count as 0.
    rec = _record(membership={"joined_date": "2020-01-01", "previous_years": bad_prior})
    assert _derive_years_member(rec, today=_TODAY) == 5


# ── application_year ─────────────────────────────────────────────────────────────────


def test_application_year_from_created_at():
    rec = _record(membership={"created_at": "2021-09-30"})
    assert _derive_application_year(rec) == 2021


def test_application_year_from_iso_timestamp():
    rec = _record(membership={"created_at": "2019-03-01T12:34:56"})
    assert _derive_application_year(rec) == 2019


@pytest.mark.parametrize("bad", [None, "", "   ", "not-a-date"])
def test_application_year_missing_or_malformed_returns_none(bad):
    assert _derive_application_year(_record(membership={"created_at": bad})) is None


def test_application_year_missing_group_returns_none():
    assert _derive_application_year({}) is None


def test_application_year_falls_back_to_joined_date_year_when_no_created_at():
    """When created_at is absent, application_year derives from the joined_date year (1a)."""
    rec = _record(membership={"joined_date": "1979-08-07"})
    assert _derive_application_year(rec) == 1979


def test_application_year_prefers_created_at_over_joined_date():
    """created_at wins when both are present (joined_date is only the fallback)."""
    rec = _record(membership={"created_at": "2021-01-02", "joined_date": "1979-08-07"})
    assert _derive_application_year(rec) == 2021


# ── evaluate() + compute_calculated_fields() (the presentation-layer entry points) ─────


def test_evaluate_delegates_to_the_derivation():
    display = calculated_field_by_key("personal.display_name")
    rec = _record(personal={"first_name": "Kim", "last_name": "Smit"})
    assert display.evaluate(rec) == "Kim Smit"


def test_compute_calculated_fields_returns_every_key_and_never_raises():
    rec = _record(
        personal={
            "first_name": "Jan",
            "name_infix": "van",
            "last_name": "Dijk",
            "birth_date": "1990-06-15",
        },
        membership={"joined_date": "2015-01-01", "created_at": "2015-01-02"},
    )
    result = compute_calculated_fields(rec)
    # Every calculated dotted key is present in the projection.
    assert set(result) == {c.dotted_key() for c in CALCULATED_FIELDS}
    assert result["personal.display_name"] == "Jan van Dijk"
    assert result["personal.birthday"] == "06-15"
    assert result["personal.birth_day"] == "15"
    assert result["personal.birth_month"] == "06"
    assert result["personal.birth_year"] == "1990"
    assert result["personal.birth_quarter"] == "2"
    assert result["membership.application_year"] == 2015
    # age / years_member are computed against the real "today"; just assert they resolved to ints.
    assert isinstance(result["personal.age"], int)
    assert isinstance(result["membership.years_member"], int)


def test_compute_calculated_fields_all_none_on_empty_record():
    result = compute_calculated_fields({})
    assert set(result) == {c.dotted_key() for c in CALCULATED_FIELDS}
    assert all(v is None for v in result.values())


def test_compute_calculated_fields_tolerates_non_mapping_record():
    # Defensive: a non-mapping record never raises; every field is None.
    result = compute_calculated_fields(None)  # type: ignore[arg-type]
    assert all(v is None for v in result.values())

# ── Spec 21 R3: scope_slug — the derived mail-address part (context-driven, MEMBERSHIP data) ──
#
# The field is derived from the tenant's scope dimension, so it needs a CONTEXT (the tenant's
# ScopeConfig) rather than only the record — the same shape ``membership_fee`` uses for its fee
# catalog. Owner decision 2026-12-06: it belongs to the MEMBERSHIP bucket.


def _scope_config(**overrides) -> ScopeConfig:
    """A tenant scope config with ONE enabled ``region`` dimension bound to the region field."""
    kwargs = {
        "key": "region",
        "field": "region",
        "enabled": True,
        "values": ("Noord Holland", "Zuid Holland"),
    }
    kwargs.update(overrides)
    return ScopeConfig(tenant_id="h-dcn", dimensions=(ScopeDimension(**kwargs),))


def _scope_ctx(config: ScopeConfig) -> dict:
    return {"scope_config": config}


def test_scope_slug_is_registered_as_membership_data():
    calc = calculated_field_by_key("membership.scope_slug")
    assert calc is not None
    assert calc.key == "scope_slug"
    assert calc.group is FieldGroup.MEMBERSHIP
    assert calc.default_functional_group() == "membership"
    assert calc.type is FieldType.STRING
    assert calc.label == {"nl": "Scope-slug", "en": "Scope slug"}
    # Its input is the dimension's BOUND FIELD — tenant config, declared as a placeholder so the
    # traceability contract stays total for a context-driven field.
    assert calc.inputs == ("<scope_dimension.field>",)
    assert calc.compute is None and calc.context_compute is not None


def test_scope_slug_derives_the_first_enabled_dimensions_value():
    record = {"overlay": {"region": "Noord Holland"}}
    assert _derive_scope_slug(record, _scope_ctx(_scope_config())) == "noord-holland"


def test_scope_slug_follows_the_bound_field_not_the_dimension_key():
    config = _scope_config(key="region", field="personal.region_label")
    record = {"personal": {"region_label": "Groningen/Drenthe"}}
    assert _derive_scope_slug(record, _scope_ctx(config)) == "groningen-drenthe"


def test_scope_slug_uses_the_first_enabled_dimension_only():
    config = ScopeConfig(
        tenant_id="soccer",
        dimensions=(
            ScopeDimension(key="season", enabled=False, values=("2024-2025",)),
            ScopeDimension(key="team", field="team", values=("A1",)),
        ),
    )
    record = {"overlay": {"team": "A1", "season": "2024-2025"}}
    assert _derive_scope_slug(record, _scope_ctx(config)) == "a1"


def test_scope_slug_is_absent_without_a_config_or_an_enabled_dimension():
    record = {"overlay": {"region": "Noord Holland"}}
    assert _derive_scope_slug(record, None) is None
    assert _derive_scope_slug(record, {}) is None
    assert _derive_scope_slug(record, _scope_ctx(_scope_config(enabled=False))) is None


def test_scope_slug_is_absent_when_the_member_has_no_value():
    record = {"personal": {"email": "lid@example.com"}}
    assert _derive_scope_slug(record, _scope_ctx(_scope_config())) is None


def test_scope_slug_is_absent_for_an_unaddressable_stored_value_never_a_raise():
    # The vocabulary is rejected at authoring/load; one bad STORED record must not break a list
    # read — the field is simply absent and the send-time guard refuses the mail (R4.1).
    record = {"overlay": {"region": "\u00d8st"}}
    assert _derive_scope_slug(record, _scope_ctx(_scope_config())) is None


def test_enrich_record_merges_scope_slug_into_the_membership_bucket():
    record = {"member_id": "m1", "overlay": {"region": "Zuid Holland"}}
    enriched = enrich_record(record, _scope_ctx(_scope_config()))
    assert enriched["membership"]["scope_slug"] == "zuid-holland"
    # The input record is never mutated (a read must not scribble on the stored shape).
    assert record == {"member_id": "m1", "overlay": {"region": "Zuid Holland"}}


def test_enrich_record_omits_the_field_when_it_cannot_be_derived():
    enriched = enrich_record({"member_id": "m1"}, None)
    assert "scope_slug" not in (enriched.get("membership") or {})


def test_build_calc_context_collects_both_tenant_config_reads():
    class Provider:
        def __init__(self):
            self.calls = []

        def get_membership_fees(self, tenant_id):
            self.calls.append(("fees", tenant_id))
            return {"currency": "EUR"}

        def get_scope_config(self, tenant_id):
            self.calls.append(("scope", tenant_id))
            return _scope_config()

    provider = Provider()
    context = build_calc_context(provider, "h-dcn")
    assert context["fee_catalog"] == {"currency": "EUR"}
    assert isinstance(context["scope_config"], ScopeConfig)
    assert provider.calls == [("fees", "h-dcn"), ("scope", "h-dcn")]
    # A provider with neither read (a provider-less service) yields no context at all.
    assert build_calc_context(object(), "h-dcn") is None
