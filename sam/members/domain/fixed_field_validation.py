"""Fixed base field validation (code-quality-fixes-2026-12-03 task 24).

The ``member_number`` tenant-format check and the fixed-field value / record validators,
moved verbatim out of :mod:`sam.members.domain.fixed_fields` (a pure structural split).
"""

from __future__ import annotations

import datetime as _dt
import re
from collections.abc import Mapping
from typing import Any

from sam.members.domain.error_codes import (
    MEMBER_NUMBER_FORMAT,
    VALIDATION_INVALID_DATE,
    VALIDATION_MUST_BE_A_STRING,
    VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER,
    VALIDATION_MUST_BE_ONE_OF,
    VALIDATION_MUST_NOT_BE_BLANK,
    VALIDATION_REQUIRED,
    VALIDATION_UNSUPPORTED_FIELD_TYPE,
    FieldError,
)
from sam.members.domain.fixed_field_model import (
    FieldType,
    FieldValidationError,
    FixedField,
    MemberNumberFormat,
)
from sam.members.domain.fixed_field_registry import FIXED_FIELDS

# ── member_number format validation (task 1.4b) ───────────────────────────────────────


def validate_member_number_format(
    value: Any, fmt: MemberNumberFormat | None
) -> FieldError | None:
    """Return a :class:`FieldError` if ``value`` violates the tenant ``member_number`` format, else None.

    Authoritative create/edit/import validation (R4.2/R4.8): a present ``member_number`` must be
    a non-blank string AND satisfy the tenant format pattern (when one is configured). An empty/
    absent format imposes no constraint beyond "non-blank string". Generation stays OUT.

    All failures carry the ``errors.member.numberFormat`` code (API standard v1.0); ``params``
    carries the format hint (``example``/``pattern``) for i18n interpolation, and ``detail`` keeps
    the English message so a client that cannot resolve the code still shows it.
    """
    if not isinstance(value, str) or not value.strip():
        return FieldError(
            code=MEMBER_NUMBER_FORMAT, detail="must be a non-blank string"
        )
    if fmt is None or fmt.is_empty():
        return None
    if not fmt.matches(value):
        example = fmt.example()
        pattern = fmt.as_regex()
        if example is not None:
            return FieldError(
                code=MEMBER_NUMBER_FORMAT,
                detail=f"must match the tenant member-number format (e.g. {example})",
                params={"example": example},
            )
        return FieldError(
            code=MEMBER_NUMBER_FORMAT,
            detail=f"must match the tenant member-number format {pattern!r}",
            params={"pattern": pattern},
        )
    return None


# ── Validation ──────────────────────────────────────────────────────────────────────

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#: Canonical non-negative integer text (ASCII digits only) — used by ``previous_years``.
_NON_NEGATIVE_INT_RE = re.compile(r"^[0-9]+$")


def _validate_date(value: Any) -> FieldError | None:
    """Return a :class:`FieldError` if ``value`` is not an ISO-8601 (YYYY-MM-DD) date, else None.

    Both the wrong-shape and the impossible-calendar-date cases carry the shared
    ``validation.invalidDate`` code; ``detail`` keeps the specific English wording.
    """
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        return FieldError(
            code=VALIDATION_INVALID_DATE, detail="must be an ISO-8601 date (YYYY-MM-DD)"
        )
    try:
        _dt.date.fromisoformat(value)
    except ValueError:
        return FieldError(
            code=VALIDATION_INVALID_DATE, detail="is not a valid calendar date"
        )
    return None


def _validate_value(fld: FixedField, value: Any) -> FieldError | None:
    """Validate a single present, non-null value against its field definition.

    Returns a :class:`FieldError` (machine ``code`` + English ``detail`` + optional ``params``),
    or None when the value is valid.

    A blank/whitespace string on an OPTIONAL field is treated as "empty" (valid) — clearing an
    optional field (e.g. wiping the Dutch ``tussenvoegsel``/name_infix) is a normal edit, not an
    error. Only a REQUIRED string/reference field rejects a blank value ("must not be blank").
    """
    if fld.type is FieldType.STRING or fld.type is FieldType.REFERENCE:
        if not isinstance(value, str):
            return FieldError(
                code=VALIDATION_MUST_BE_A_STRING, detail="must be a string"
            )
        if not value.strip():
            if fld.required:
                return FieldError(
                    code=VALIDATION_MUST_NOT_BE_BLANK, detail="must not be blank"
                )
            return None
        # previous_years is canonical non-negative integer text (one admin-entered tenure value).
        if fld.key == "previous_years" and not _NON_NEGATIVE_INT_RE.fullmatch(
            value.strip()
        ):
            return FieldError(
                code=VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER,
                detail="must be a non-negative whole number",
            )
        return None

    if fld.type is FieldType.DATE:
        return _validate_date(value)

    if fld.type is FieldType.ENUM:
        # An ENUM with no `choices` is an OPEN enum (its value list is tenant config, R4.2):
        # the base only requires a well-formed non-blank string; the resolved tenant field
        # (with tenant-supplied choices) enforces membership downstream.
        if fld.choices is None:
            if not isinstance(value, str) or not value.strip():
                return FieldError(
                    code=VALIDATION_MUST_BE_A_STRING,
                    detail="must be a non-blank string",
                )
            return None
        if value not in fld.choices:
            allowed = ", ".join(fld.choices)
            return FieldError(
                code=VALIDATION_MUST_BE_ONE_OF,
                detail=f"must be one of: {allowed}",
                params={"allowed": list(fld.choices)},
            )
        return None

    # Defensive: an unknown type in the registry is a programming error, not user input.
    return FieldError(
        code=VALIDATION_UNSUPPORTED_FIELD_TYPE,
        detail=f"unsupported field type: {fld.type}",
    )


def validate_fixed_fields(
    member: Mapping[str, Any],
    *,
    partial: bool = False,
) -> None:
    """Validate a member record's **fixed** (personal + membership) data.

    ``member`` is the record shape from the design data model — a mapping with ``personal`` and
    ``membership`` sub-mappings. Only the fixed base registry is checked here; the per-tenant
    variable overlay, scope values, and the membership-type *catalog reference* are validated
    elsewhere (see module docstring).

    Rules enforced:
    - **required** fields must be present and non-null (unless ``partial=True``, used for
      update/patch flows where absent keys mean "leave unchanged");
    - present, non-null values must satisfy their field **type** (string non-blank; date
      ISO-8601; an OPEN enum like ``status``/``gender`` a non-blank string, with the resolved
      tenant choices enforcing membership downstream; reference a non-blank code);
    - a ``None`` value clears an **optional** field (allowed) but fails a **required** one.

    Raises :class:`FieldValidationError` (with a key→reason map) if anything is invalid;
    returns None on success.
    """
    errors: dict[str, FieldError] = {}

    for fld in FIXED_FIELDS:
        group_data = member.get(fld.group.value)
        present_group = isinstance(group_data, Mapping)
        has_key = present_group and (fld.key in group_data)
        value = group_data.get(fld.key) if present_group else None

        if not has_key or value is None:
            # Missing/null: an error only if required and we are not doing a partial update.
            missing = (not has_key) or (value is None)
            if fld.required and missing and not (partial and not has_key):
                errors[fld.dotted_key()] = FieldError(
                    code=VALIDATION_REQUIRED, detail="is required"
                )
            continue

        reason = _validate_value(fld, value)
        if reason is not None:
            errors[fld.dotted_key()] = reason

    if errors:
        raise FieldValidationError(errors)
