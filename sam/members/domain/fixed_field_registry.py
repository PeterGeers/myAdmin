"""Fixed base field registry — the CONTENTS (code-quality-fixes-2026-12-03 task 24).

``PERSONAL_FIELDS`` / ``MEMBERSHIP_FIELDS`` / ``FIXED_FIELDS`` + ``FIXED_FIELD_GROUPS`` and
their lookups, moved verbatim out of :mod:`sam.members.domain.fixed_fields` (a pure
structural split; nothing here changed). Import-time duplicate-dotted-key guard included.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sam.members.domain.fixed_field_model import (
    EnumOption,
    FieldGroup,
    FieldType,
    FixedField,
)

# ── The registry (personal + membership) — one FixedField per Fixed classification row ─

PERSONAL_FIELDS: tuple[FixedField, ...] = (
    # Name parts (universal) — classification: `first_name, last_name, name_infix, initials`.
    # first_name is OPTIONAL (platform contract): the h-dcn sheet carries ~58 organisation /
    # contact rows (dealers, sister clubs, sponsors) that have an Achternaam (org name) but no
    # Voornaam. A first name is NOT essential to identity; `last_name` stays the required
    # identity anchor. Requiring it would make those contact rows un-importable.
    FixedField(
        key="first_name",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Voornaam", "en": "First name"},
        order=10,
    ),
    FixedField(
        key="last_name",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=True,
        label={"nl": "Achternaam", "en": "Last name"},
        order=20,
    ),
    FixedField(
        key="name_infix",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Tussenvoegsel", "en": "Name infix"},
        order=30,
    ),
    FixedField(
        key="initials",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Initialen", "en": "Initials"},
        order=40,
    ),
    # Birth date — classification: `birth_date` (Fixed). `age`/`birthday` are Calculated (task 1.3).
    FixedField(
        key="birth_date",
        group=FieldGroup.PERSONAL,
        type=FieldType.DATE,
        required=False,
        label={"nl": "Geboortedatum", "en": "Date of birth"},
        order=50,
    ),
    # Gender — Fixed field, **Parameter enum values** (R4.2): open enum, tenant supplies choices.
    FixedField(
        key="gender",
        group=FieldGroup.PERSONAL,
        type=FieldType.ENUM,
        required=False,
        choices=None,  # tenant config (e.g. h-dcn M/V/X/N) via members.field_overlay
        label={"nl": "Geslacht", "en": "Gender"},
        order=60,
    ),
    # Contact — classification: `email` (Fixed), `phone` (Fixed). NOTE: `email` is NOT
    # required. It is account identity WHEN a member is also a login user, but most members
    # are records-only (e.g. ~66% of the h-dcn Ledenbestand have no email). Requiring it would
    # make the majority of a real membership un-importable, so the platform keeps it optional;
    # a tenant that runs member logins enforces email presence at the account-creation edge,
    # not on the member record.
    FixedField(
        key="email",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "E-mail", "en": "Email"},
        order=70,
    ),
    FixedField(
        key="phone",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Telefoon", "en": "Phone"},
        order=80,
    ),
    # Address (universal) — classification group "address" is the FUNCTIONAL/display group
    # (parameter-driven, task 1.4a); these fields STORE under `personal`.
    FixedField(
        key="street",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Straat", "en": "Street"},
        order=90,
    ),
    FixedField(
        key="postal_code",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Postcode", "en": "Postal code"},
        order=100,
    ),
    FixedField(
        key="city",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Woonplaats", "en": "City"},
        order=110,
    ),
    FixedField(
        key="country",
        group=FieldGroup.PERSONAL,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Land", "en": "Country"},
        order=120,
    ),
)

MEMBERSHIP_FIELDS: tuple[FixedField, ...] = (
    # member_number — Fixed **string** (never numeric), OPTIONAL (s5k). Manual entry / import;
    # NO auto-generation and NO uniqueness guard — a duplicate is a data-quality concern, not a
    # write-time conflict. The optional tenant format pattern (task 1.4b) only validates a
    # PRESENT value; sponsors/clubs/numberless members persist with an empty member_number.
    FixedField(
        key="member_number",
        group=FieldGroup.MEMBERSHIP,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Lidnummer", "en": "Member number"},
        order=10,
    ),
    # status — Fixed field, **Parameter enum values** (R4.2): an OPEN enum, exactly like
    # `gender`. `choices=None` means the tenant supplies the authoritative value list via
    # `members.field_overlay`; a tenant-authored value (e.g. `died`/"Overleden") survives
    # save → projection → resolved config and validates, with no platform-closed state set.
    # The `options` below are only a minimal DEFAULT SEED (sensible starting values incl.
    # `application`, the create-time default) a fresh tenant can relabel/extend — they are
    # seed DATA, not a validation gate.
    FixedField(
        key="status",
        group=FieldGroup.MEMBERSHIP,
        type=FieldType.ENUM,
        required=True,
        choices=None,  # open enum — tenant supplies the value list via members.field_overlay
        # Minimal default-seed options (R4.11) with {nl,en} labels: sensible starting status
        # values a new tenant may relabel/extend. No `roles` restriction in the base; the
        # resolved tenant field (its overlay choices) enforces membership downstream.
        options=(
            EnumOption(
                value="application", label={"nl": "Aanmelding", "en": "Application"}
            ),
            EnumOption(
                value="pending", label={"nl": "In behandeling", "en": "Pending"}
            ),
            EnumOption(value="active", label={"nl": "Actief", "en": "Active"}),
            EnumOption(value="suspended", label={"nl": "Geschorst", "en": "Suspended"}),
            EnumOption(value="lapsed", label={"nl": "Verlopen", "en": "Lapsed"}),
            EnumOption(value="left", label={"nl": "Uitgeschreven", "en": "Left"}),
        ),
        label={"nl": "Status", "en": "Status"},
        order=20,
    ),
    # membership_type — Fixed reference to the Lidmaatschap Beheer catalog (tenant data, C8).
    # The registry shape-checks the value; the authoritative live-catalog reference check is
    # the MembershipService's. Value-level role gating on options is task 1.4c.
    FixedField(
        key="membership_type",
        group=FieldGroup.MEMBERSHIP,
        type=FieldType.REFERENCE,
        required=True,
        label={"nl": "Lidmaatschapstype", "en": "Membership type"},
        order=30,
    ),
    # joined_date — Fixed date, required. `years_member` is Calculated from it (task 1.3).
    FixedField(
        key="joined_date",
        group=FieldGroup.MEMBERSHIP,
        type=FieldType.DATE,
        required=True,
        label={"nl": "Ingangsdatum", "en": "Joined date"},
        order=40,
    ),
    # previous_years — Admin-entered prior tenure for a rejoin (one non-negative integer, stored as
    # canonical decimal text; the field model has no integer type). Optional/default 0 — no history,
    # no accumulation. `years_member` adds it to the current period's tenure.
    FixedField(
        key="previous_years",
        group=FieldGroup.MEMBERSHIP,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Eerdere lidmaatschapsjaren", "en": "Previous membership years"},
        order=41,
    ),
    # System timestamps — Fixed (system). Classification functional group is "administrative";
    # STORAGE bucket is `membership` (the FieldGroup enum stays personal/membership). Optional at
    # the registry level — they are stamped by the repository, not required user input.
    FixedField(
        key="created_at",
        group=FieldGroup.MEMBERSHIP,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Aangemaakt op", "en": "Created at"},
        functional_group="administrative",  # display group per the classification table (R4.9)
        order=90,
    ),
    FixedField(
        key="updated_at",
        group=FieldGroup.MEMBERSHIP,
        type=FieldType.STRING,
        required=False,
        label={"nl": "Bijgewerkt op", "en": "Updated at"},
        functional_group="administrative",  # display group per the classification table (R4.9)
        order=100,
    ),
)

#: The full fixed base registry, personal first then membership, both in ``order``.
FIXED_FIELDS: tuple[FixedField, ...] = PERSONAL_FIELDS + MEMBERSHIP_FIELDS

#: The registry grouped by first-class (storage) attribute (the shape resolved config is served in).
FIXED_FIELD_GROUPS: Mapping[FieldGroup, tuple[FixedField, ...]] = {
    FieldGroup.PERSONAL: PERSONAL_FIELDS,
    FieldGroup.MEMBERSHIP: MEMBERSHIP_FIELDS,
}

# Fail fast at import time if two fields ever collide on a canonical dotted key — the
# registry is the single source of truth for field names, so duplicates must be impossible.
_seen_keys: set[str] = set()
for _f in FIXED_FIELDS:
    _dotted = _f.dotted_key()
    if _dotted in _seen_keys:
        raise ValueError(f"duplicate canonical fixed-field key: {_dotted}")
    _seen_keys.add(_dotted)
del _seen_keys, _f, _dotted


# ── Lookups ───────────────────────────────────────────────────────────────────────────

_FIELD_BY_DOTTED: Mapping[str, FixedField] = {f.dotted_key(): f for f in FIXED_FIELDS}


def field_by_key(dotted_key: str) -> FixedField | None:
    """Return the :class:`FixedField` for a canonical dotted key (``group.field``), or None."""
    return _FIELD_BY_DOTTED.get(dotted_key)


def canonical_keys() -> tuple[str, ...]:
    """All canonical dotted keys in registry order — the field-name source of truth."""
    return tuple(f.dotted_key() for f in FIXED_FIELDS)


# ── Enum-option helpers (R4.11 / R4.12) ───────────────────────────────────────────────


def option_values(options: Sequence[EnumOption] | None) -> tuple[str, ...]:
    """The bare option *values* of a rich enum-option list (for value-membership checks)."""
    return tuple(o.value for o in (options or ()))


def roles_for_option(
    options: Sequence[EnumOption] | None, value: Any
) -> frozenset[str] | None:
    """Return the role gate for the option whose value == ``value`` (R4.12).

    Returns ``None`` when the value is not a role-restricted option (unknown value, or an
    option with no ``roles`` → open to anyone who may edit the field); returns a frozenset of
    permitted roles when the option is gated. Callers use this to authoritatively reject a
    create/edit that sets a role-restricted value the caller may not choose.
    """
    for opt in options or ():
        if opt.value == value:
            return frozenset(opt.roles) if opt.roles else None
    return None
