"""Fixed base field registry — the VALUE MODEL (code-quality-fixes-2026-12-03 task 24).

The enums, the rich enum-option model, the member-number / field-format descriptors and the
``FixedField`` / ``FieldValidationError`` definitions, moved verbatim out of
:mod:`sam.members.domain.fixed_fields`, which re-exports them so its import surface is
unchanged. Pure data shapes — it holds no registry contents and no validation logic.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from sam.members.domain.error_codes import FieldError

# ── Enumerations ────────────────────────────────────────────────────────────────────


class FieldGroup(str, Enum):
    """The top-level **storage** buckets of the member record the fixed fields live under.

    Structural and fixed-by-origin (distinct from the parameter-driven *functional/display*
    group of R4.9). These map 1:1 to the first-class attributes of the tenant-scoped member
    record (``member["personal"][...]`` / ``member["membership"][...]``). Address fields store
    under ``personal``; system timestamps store under ``membership``.
    """

    PERSONAL = "personal"
    MEMBERSHIP = "membership"


class FieldType(str, Enum):
    """Canonical value types the base registry validates. Storage-agnostic (no DB types)."""

    STRING = "string"
    DATE = "date"  # ISO-8601 calendar date, YYYY-MM-DD
    ENUM = "enum"  # value must be one of ``FixedField.choices`` (None → open, tenant config)
    REFERENCE = "reference"  # a code that references another entity (e.g. catalog); shape-checked only


# ── Enum options + value-level role gating (R4.11 / R4.12) ────────────────────────────


@dataclass(frozen=True)
class EnumOption:
    """One selectable option of an ``ENUM`` field — ``{value, label{nl,en}, roles?}`` (R4.11/R4.12).

    This is the single model for a dropdown option wherever an option list lives (design
    "Dropdown / enum fields", buckets 1/2): the enum *values* of a Fixed field (``gender`` /
    ``status``) and the ``choices`` of a Parameter/overlay field. ``value`` is the stored,
    canonical option value; ``label`` is the localized ``{nl,en}`` display text the frontend
    renders; ``roles`` is the **value-level role gate** (R4.12) — the set of roles permitted to
    SELECT this option. An option with **no** ``roles`` (``None``/empty) is available to anyone
    who may edit the field; a non-empty ``roles`` restricts the option to those roles.

    Enforcement (design "Role-restricted enum values"): the frontend filters a dropdown to the
    caller's allowed options as a convenience, but the **domain layer authoritatively rejects**
    a create/edit that sets a role-restricted value the caller may not choose (see
    :func:`roles_for_option`). Frozen because it is shared config, never mutated in place.

    **Unified enum model (03b, BU-1, Req 3.1).** This is the one spine shape every selectable
    field's vocabulary hangs off — the per-kind catalog is being collapsed onto the field's own
    options — so two per-option attributes are carried here:

    - ``allowed`` — the **retired/grandfather flag** (Req 3.2). ``True`` means the option is
      OFFERED in the picker; ``False`` means it is RETIRED: hidden from the picker for new /
      changed records, WHILE existing stored values equal to it stay valid, displayed, and
      accepted on read and validation. It is freely toggleable both ways. It defaults to ``True``
      so an **absent** ``allowed`` in stored/authored data reads as allowed (back-compat: every
      existing option predates the flag and must keep being offered).
    - ``order`` — the option's render / default-selection rank. ``None`` means "unranked"
      (authoring may leave it unset). The default supplied for a field that is off the form / is
      required is the first ``allowed:true`` option by ``order`` (Req 3.4a) — a tie or an absent
      ``order`` falls back to the option's position in the list.
    """

    value: str
    label: Mapping[str, str] = field(default_factory=dict)
    roles: Sequence[str] | None = None
    allowed: bool = True
    order: int | None = None

    def allows_role(self, caller_roles: Sequence[str]) -> bool:
        """Return True if a caller holding ``caller_roles`` may select this option (R4.12).

        Open (unrestricted) options are always allowed; a role-restricted option is allowed
        only when the caller holds at least one of the option's ``roles``.
        """
        if not self.roles:
            return True
        return any(r in set(self.roles) for r in (caller_roles or ()))


@dataclass(frozen=True)
class MemberNumberFormat:
    """A tenant-configurable ``member_number`` format constraint (R4.2/R4.8, task 1.4b).

    ``member_number`` stays a Fixed **string** (never numeric); its *format* is tenant
    Parameter config. A tenant expresses the format one of two ways (mutually usable):

    - a **prefix + zero-padded width** (e.g. ``prefix="Nr-"``, ``width=4`` → ``Nr-0001``): the
      value must equal the prefix followed by exactly ``width`` digits; or
    - a **regex** (``regex=r"..."``): the value must fully match it.

    When both are given the regex takes precedence. An empty format (the default) imposes no
    constraint beyond the base "non-blank string". **There is no generation (s5k)** — the number
    is supplied by manual entry / import; this only *validates* a PRESENT entered value
    (create/edit/import), and an absent value is allowed (member_number is optional).
    """

    prefix: str = ""
    width: int = 0
    regex: str | None = None

    def is_empty(self) -> bool:
        """True when this format imposes no constraint (no regex and no positive width)."""
        return not self.regex and self.width <= 0

    def as_regex(self) -> str | None:
        """Return the effective regex for this format, or ``None`` when unconstrained.

        A supplied ``regex`` wins; otherwise a ``prefix``+``width`` is compiled into an
        anchored ``^<escaped-prefix>\\d{width}$`` pattern.
        """
        if self.regex:
            return self.regex
        if self.width > 0:
            return rf"^{re.escape(self.prefix)}\d{{{int(self.width)}}}$"
        return None

    def matches(self, value: str) -> bool:
        """True if ``value`` satisfies the format (an empty format matches any non-blank string)."""
        pattern = self.as_regex()
        if pattern is None:
            return True
        try:
            return re.fullmatch(pattern, value) is not None
        except re.error:
            # A malformed tenant regex is a config bug — fail closed (nothing matches) rather
            # than silently accepting; the authoring-time validation should have caught it.
            return False

    def example(self) -> str | None:
        """A human-readable example value (``prefix`` + ``width`` zeros+1), for error messages."""
        if self.regex:
            return None
        if self.width > 0:
            return f"{self.prefix}{1:0{int(self.width)}d}"
        return None


@dataclass(frozen=True)
class FieldFormat:
    """A declarative, named field VALIDATOR attached to a field (R7.1, D16).

    Generalizes the :class:`MemberNumberFormat` precedent from a single hardcoded constraint to
    a config-driven one: instead of baking a checker into code, a field carries a ``checker``
    token (a key into the platform-defined validator registry built in
    :mod:`sam.members.domain.field_formats`, task 3.2 — e.g. ``EMAIL`` / ``IBAN``) plus optional
    ``params`` the checker interprets. The attribute itself is pure DATA — it names a checker and
    its parameters; it holds NO validation logic (the registry owns the callables). This keeps the
    field model storage-agnostic exactly like ``MemberNumberFormat``.

    Defaults to "no format" (``None`` on the field). ``params`` is a mapping the registered checker
    reads (empty by default); ``checker`` is the registry token the platform defines (a tenant
    picks a known token, it never authors code — R7.7). Conditionality is NOT expressed here: a
    field's existing ``show_when`` governs whether the format runs (R7.4), so a hidden field is
    neither required nor format-checked. Frozen because it is shared config, never mutated in
    place.
    """

    checker: str
    params: Mapping[str, Any] = field(default_factory=dict)


#: The canonical dotted key of the member-number field (single source of truth).
MEMBER_NUMBER_FIELD_KEY = "membership.member_number"


# ── Field definition ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FixedField:
    """One platform-fixed field: its canonical key, storage group, type, and validation rules.

    ``key`` is the **canonical field key** (English, ``snake_case``) — the single source of truth
    for the field's name. ``group`` places it under a first-class member attribute (its STORAGE
    bucket). Instances are frozen (immutable) because the base registry is a constant shared by
    every tenant. ``choices`` is optional even for ``ENUM`` fields: an ``ENUM`` with no ``choices``
    is an **open** enum whose value list is tenant config (R4.2, e.g. ``gender``).
    """

    key: str
    group: FieldGroup
    type: FieldType
    required: bool = False
    label: Mapping[str, str] = field(
        default_factory=dict
    )  # i18n, e.g. {"nl": ..., "en": ...}
    choices: Sequence[str] | None = (
        None  # for FieldType.ENUM (None → open/tenant-config)
    )
    options: Sequence[EnumOption] | None = (
        None  # rich enum options {value,label,roles?} (R4.11/R4.12)
    )
    functional_group: str | None = (
        None  # base default display group (R4.9); None → storage group
    )
    member_number_format: MemberNumberFormat | None = (
        None  # only meaningful for member_number (task 1.4b)
    )
    show_when: Mapping[str, Any] | None = (
        None  # per-field conditional-visibility condition (R4.12)
    )
    order: int = 0
    # ── Public member-application attributes (D20; R4.2/R4a/R4b/R7.1) ──────────────────
    # The four sibling attributes the public application form reads, carried the same way as
    # `member_number_format` (pure data, authored in Flask → projected onto `config#fields`,
    # read-only on the SAM plane). Defaults keep every existing field OFF the public form and
    # back-compatible: a tenant that authors none of these is unaffected.
    application_visible: bool = False  # on the public application form? (R4.2/R4.3)
    application_required: bool = False  # required ON THE FORM (overlay-only, R4b)
    application_choices: tuple[str, ...] | None = (
        None  # enum application SUBSET (R4a); None → full set
    )
    format: FieldFormat | None = None  # declarative field validator (R7.1); None → none

    def dotted_key(self) -> str:
        """Fully-qualified path of the field in the record, e.g. ``membership.status``."""
        return f"{self.group.value}.{self.key}"

    def default_functional_group(self) -> str:
        """The field's base functional (display) group — its explicit value or its storage group.

        The *functional group* (R4.9) is a presentation attribute distinct from the STORAGE
        bucket (:class:`FieldGroup`). Fixed fields get a base default here (which a tenant may
        override via ``members.field_overlay`` ``fixed_overrides``); when unset it falls back to
        the field's storage group so every resolved field always carries a non-empty group.
        """
        return self.functional_group or self.group.value


class FieldValidationError(Exception):
    """Raised when a member's fixed data fails base-registry validation.

    Carries ``errors`` — a mapping of dotted field key → :class:`FieldError` (a machine ``code``
    + human ``detail`` + optional ``params``, RFC 9457 per-entry) — so callers (the domain
    service / handler) can surface all problems at once, LOCALIZED via the code, rather than one
    raw English string at a time (API response & error standard v1.0).
    """

    def __init__(self, errors: Mapping[str, FieldError]):
        self.errors: dict[str, FieldError] = dict(errors)
        detail = "; ".join(f"{k}: {v.detail}" for k, v in self.errors.items())
        super().__init__(f"fixed-field validation failed: {detail}")
