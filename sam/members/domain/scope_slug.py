"""
Spec 21 (R1) — the **frozen scope-value -> email-safe slug rule**, one module (module plane).

This implements [`scope-slug-rule.md`] verbatim (``.kiro/specs/Members/21 - scope-slug-merge-
variable/scope-slug-rule.md``), which is the normative, VERSIONED document: a change to the rule is a
breaking change to a public mail-address contract, so the rule is proved by tests here and is not
re-tuned to fit a caller.

Why it exists: a tenant's scope value (``region`` = ``Noord Holland`` for h-dcn) is the middle segment
of the mailbox that receives that region's mail (``secretaris.noord-holland@h-dcn.nl``). The prefix
and the domain stay static in each tenant's template; this module produces the middle segment only.
It is exposed as the single merge variable ``{{scope_slug}}`` — as a DERIVED FIELD (see the spec's
DD-3), so it travels through the ordinary field/merge planes and no send path stamps anything.

Built **on** :func:`sam.members.domain.scope_canon.scope_canon` (DD-1): this module adds no second
normalization, and it is the ONLY implementation of the derivation (R9.1 — the Flask plane has no
copy; the MySQL plane never derives a slug).

Properties the tests pin (design §4 and §11):

- **Pure** — no I/O, no globals mutated, no tenant literal (steering 36).
- **Total on a declared vocabulary, raising otherwise** — a value that cannot be addressed is a
  CONFIGURATION fault (rejected at load and at the one authoring seam), never a silent mangling at
  send time (R2).
- **Idempotent** — ``scope_slug(scope_slug(v)) == scope_slug(v)`` for every accepted ``v`` (R1.4),
  because a slug's ``-`` re-canonicalizes to a space and back to ``-``.
- **Deliberately NOT injective** — every substituted run collapses to one ``-``, so ``Nord & Zuid``
  and ``Nord Zuid`` share ``nord-zuid`` (DD-9). Uniqueness therefore lives at the VOCABULARY (the
  load-time / authoring-time collision check), never in this function.

Consumers: the pre-deploy vocabulary audit (``scripts/audit_scope_slug_vocabulary.py``), the
load-time validator (``scope_dimensions._reject_invalid_config``) and the authoring seam
(``PUT /members/config/scope``).
"""

from __future__ import annotations

import re

from sam.members.domain.scope_canon import scope_canon

__all__ = [
    "MAX_SCOPE_SLUG_LENGTH",
    "RESERVED_SCOPE_SLUG",
    "SCOPE_SLUG_PATTERN",
    "ScopeSlugError",
    "has_lost_letters",
    "is_reserved_scope_slug_key",
    "scope_slug",
    "scope_slug_ok",
]

#: What a slug may look like -- the frozen grammar (rule doc §Contract step 6).
SCOPE_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

#: Local-part budget: 64 total - len("secretaris.") = 53 (rule doc §Invariants).
MAX_SCOPE_SLUG_LENGTH = 53

#: Every run of characters a slug may not carry (whitespace, punctuation, symbols) -> one "-".
_NON_ALNUM_RUN = re.compile(r"[^a-z0-9]+")

#: The reserved merge-key namespace (design §8) -- ONE definition per plane.
RESERVED_SCOPE_SLUG = "scope_slug"


class ScopeSlugError(ValueError):
    """The value cannot be addressed at all (blank, lossy, or over the length budget)."""


def has_lost_letters(canonical: str) -> bool:
    """DD-2: a canon character that is a LETTER but not ``a-z`` would be silently lost."""
    return any(ch.isalpha() and not ("a" <= ch <= "z") for ch in canonical)


def scope_slug(value: object) -> str:
    """The frozen scope value -> email-safe slug rule. Raises :class:`ScopeSlugError`."""
    canonical = scope_canon(value)                       # DD-1: the ONE canonicalization
    if not canonical:
        raise ScopeSlugError("a scope value must not be blank")
    if has_lost_letters(canonical):
        raise ScopeSlugError(
            f"scope value {value!r} carries a letter that cannot be represented in an "
            "ASCII email local-part (a-z only)"
        )
    slug = _NON_ALNUM_RUN.sub("-", canonical).strip("-")  # casefolded already, by canon
    if not SCOPE_SLUG_PATTERN.fullmatch(slug):
        raise ScopeSlugError(f"scope value {value!r} yields no valid slug ({slug!r})")
    if len(slug) > MAX_SCOPE_SLUG_LENGTH:
        raise ScopeSlugError(
            f"scope value {value!r} yields a {len(slug)}-character slug "
            f"(max {MAX_SCOPE_SLUG_LENGTH})"
        )
    return slug


def scope_slug_ok(value: object) -> bool:
    """Non-raising variant, for load-time ``reasons`` maps that must collect every problem."""
    try:
        scope_slug(value)
    except ScopeSlugError:
        return False
    return True


# -- The ONE rejection wording (design §6.4), quoted by BOTH SAM seams and their tests ----------
#
# The load-time validator (``scope_dimensions._reject_invalid_config``) and the authoring seam
# (``PUT /members/config/scope``) raise different exception types but must say the same sentence,
# so an operator sees one instruction whichever door they came through. Keeping the fragments HERE
# -- beside the rule that produces them -- is what stops the two seams from drifting apart.

#: ``<raw>`` canonicalizes to nothing (blank, whitespace, or a separator run).
REASON_BLANK = "is blank"
#: ``<raw>`` carries a letter that an ASCII local-part cannot represent (``\u00d8``, ``\u0436``, ``\u00e6``).
REASON_LOST_LETTER = "contains a letter that is not a-z"
#: ``<raw>`` is punctuation/symbols only, so the substituted slug is empty.
REASON_NO_SLUG = "yields no valid slug (only punctuation or symbols)"
#: ``<raw>`` derives a slug over the local-part budget.
REASON_TOO_LONG = f"yields a slug longer than {MAX_SCOPE_SLUG_LENGTH} characters"


def scope_slug_problem(value: object) -> str | None:
    """The §6.4 reason fragment when ``value`` cannot be an address part, else ``None``.

    Mirrors :func:`scope_slug` step for step, in the same order, so the wording can never describe
    a different outcome than the rule produces. The suite pins the equivalence
    (``scope_slug_problem(v) is None`` iff ``scope_slug_ok(v)``) as a property.
    """
    canonical = scope_canon(value)
    if not canonical:
        return REASON_BLANK
    if has_lost_letters(canonical):
        return REASON_LOST_LETTER
    slug = _NON_ALNUM_RUN.sub("-", canonical).strip("-")
    if not SCOPE_SLUG_PATTERN.fullmatch(slug):
        return REASON_NO_SLUG
    if len(slug) > MAX_SCOPE_SLUG_LENGTH:
        return REASON_TOO_LONG
    return None


def scope_slug_message(value: object) -> str:
    """The rejection sentence for a value that cannot be addressed (§6.4)."""
    problem = scope_slug_problem(value) or REASON_BLANK
    return f"scope value {value!r} cannot be used as an email address part: {problem}"


def scope_slug_collision_message(first: object, second: object, slug: str) -> str:
    """The rejection sentence for two declared values that become ONE address part (§6.4)."""
    return f"scope values {first!r} and {second!r} both become the address part {slug!r}"


def is_reserved_scope_slug_key(key: str) -> bool:
    """True for ``scope_slug`` and ``scope_slug.<dimension>`` -- the reserved namespace."""
    return key == RESERVED_SCOPE_SLUG or key.startswith(f"{RESERVED_SCOPE_SLUG}.")
