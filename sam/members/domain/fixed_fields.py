"""
S5c Task 1.2 — the **fixed base field registry** (personal + membership), broadened
row-by-row from the s5c design "Field classification table" (design Data Models, R4.1/R4.10).

This is the platform-owned base of the member data model (R4.3, design C-FIELDS). It defines
the fields that are **identical for every tenant** and are stored as **first-class attributes**
of the tenant-scoped member record, using **English canonical ``snake_case`` keys** + ``{nl,en}``
labels (R4.6/R4.7). Every entry here is one **Fixed** row of the classification table; no field
is defined that is not a Fixed row, and no Fixed row is left unimplemented (task 1.5 asserts the
table ⇄ definitions mapping is total).

The base, grouped by **storage** bucket (structural, fixed by origin — distinct from the
parameter-driven *functional/display* group of R4.9, which lives on ``ResolvedField`` and is
NOT set here):

    personal:    first_name, last_name, name_infix, initials, birth_date, gender,
                 email, phone, street, postal_code, city, country
                 (address fields STORE under ``personal``; their display group "address" is
                 parameter-driven, task 1.4a — not here)
    membership:  member_number, status, membership_type, joined_date, previous_years,
                 created_at, updated_at   (the last two are system timestamps; per the
                 classification table their functional group is "administrative", but their
                 STORAGE bucket is ``membership`` — the FieldGroup enum stays personal/membership)

It is deliberately **storage-agnostic** (no DynamoDB, no boto3) and **tenant-agnostic**
(no ``if tenant == ...``) — it is the fixed half of ``FieldResolver.resolve(tenant_id)``, over
which the per-tenant *variable* overlay (``members.field_overlay``) is merged. The registry owns:

- the **canonical field keys** (the single source of truth for field names — no free strings
  scattered across handlers/repository), grouped and ordered, and
- **validation** of a member's fixed data against those field definitions (required-ness and
  type; ``status`` is an OPEN enum validated as a non-blank string, like ``gender``),

so the domain layer (and only the domain layer) is the authoritative validator; the React
frontend renders the resolved config and is never trusted to enforce a rule.

R4.2 — **a Fixed field MAY have Parameter enum values.** ``gender`` and ``status`` are Fixed
fields whose *value list* is tenant config (buckets 1/4 of design "Dropdown / enum fields"). The
registry does NOT hardcode a tenant's vocabulary:
- ``status`` is an **OPEN** enum (``choices=None``), exactly like ``gender``: the tenant
  supplies the authoritative value list via ``members.field_overlay``, so a tenant-authored
  value (e.g. ``died``/"Overleden") survives save → projection → resolved config and
  validates. The base only carries a minimal default-seed ``options`` list (incl.
  ``application``, the create-time default) a fresh tenant may relabel/extend.
- ``gender`` is a Fixed enum with **no baked-in choices** — its option list is tenant-supplied via
  ``members.field_overlay`` (so h-dcn's ``M/V/X/N`` is data, not a code constant). Until a tenant
  supplies choices the base leaves them open (any non-blank string).

R4.8 — **``member_number`` is an OPTIONAL Fixed ``string``** (never numeric; s5k): stable,
sortable, and leading-zero-safe. Its tenant **format pattern** (e.g. ``Nr-0001`` / a regex) is a
Parameter added in task 1.4b and only validates a PRESENT value; **there is no generation and no
uniqueness guard** — the number is supplied by manual entry / import (a duplicate is a
data-quality concern, not a write-time conflict).

What this module is NOT:
- It does not validate the *variable overlay* (that is resolved per tenant by ``FieldResolver``).
- It does not enforce the ``member_number`` **format pattern** (task 1.4b) or **value-level enum
  role gating** (task 1.4c) — those are added by later tasks on the resolved field.
- It does not validate ``membership_type`` against the Lidmaatschap Beheer catalog — the registry
  only guarantees the value is a well-formed non-empty code; the authoritative *reference* check
  against a live catalog entry is the MembershipService's job (C8).
- It does not validate ``scope_values`` (``region`` is a scope dimension, ``members.scope_dimensions``).
"""

from __future__ import annotations

from sam.members.domain.error_codes import FieldError
from sam.members.domain.fixed_field_model import (
    MEMBER_NUMBER_FIELD_KEY,
    EnumOption,
    FieldFormat,
    FieldGroup,
    FieldType,
    FieldValidationError,
    FixedField,
    MemberNumberFormat,
)

# Private helpers re-exported for SURFACE COMPATIBILITY: the error-code test reaches
# ``fixed_fields._validate_value`` (they are not part of the module's API surface).
from sam.members.domain.fixed_field_registry import (  # noqa: F401
    _FIELD_BY_DOTTED,
    FIXED_FIELD_GROUPS,
    FIXED_FIELDS,
    MEMBERSHIP_FIELDS,
    PERSONAL_FIELDS,
    canonical_keys,
    field_by_key,
    option_values,
    roles_for_option,
)
from sam.members.domain.fixed_field_validation import (  # noqa: F401
    _ISO_DATE_RE,
    _validate_date,
    _validate_value,
    validate_fixed_fields,
    validate_member_number_format,
)

__all__ = [
    "FIXED_FIELDS",
    "FIXED_FIELD_GROUPS",
    "MEMBERSHIP_FIELDS",
    "MEMBER_NUMBER_FIELD_KEY",
    "PERSONAL_FIELDS",
    "EnumOption",
    "FieldError",
    "FieldFormat",
    "FieldGroup",
    "FieldType",
    "FieldValidationError",
    "FixedField",
    "MemberNumberFormat",
    "canonical_keys",
    "field_by_key",
    "option_values",
    "roles_for_option",
    "validate_fixed_fields",
    "validate_member_number_format",
]
