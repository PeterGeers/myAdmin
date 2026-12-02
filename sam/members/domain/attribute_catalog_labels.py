"""
Members attribute catalog — the i18n label rule (design §3; R3.3, R3.5, R3.7).

The catalog records HOW a label is named and resolved, not just its text: the convention
name, the missing-locale fallback order, the shipped-label resource-key scheme, and the pure
resolve-with-precedence merge. That is one self-contained concern, split out of
``attribute_catalog.py`` (code-quality task 14) so each module stays under the review-size
limit.

It is storage-agnostic and tenant-agnostic — constants plus pure functions, no DynamoDB,
no boto3, no tenant branches — so it imports safely beside the registries in one process,
exactly like the rest of this domain layer. ``attribute_catalog.py`` re-exports every public
name from here, so the module's ``__all__`` (the surface the serializer, authoring UI and the
drift tests import) is unchanged.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

__all__ = [
    "LABEL_CONVENTION",
    "LABEL_FALLBACK_ORDER",
    "LABEL_KEY_SCHEME",
    "LabelKeyScheme",
    "resolve_label",
]


#: The i18n label rule recorded IN the catalog artifact (R3.7, design §3): resource-key defaults
#: for shipped labels, overridden by a tenant's inline per-language dict; the authoring UI and the
#: save-time validator read this rule from the artifact, not from folklore.
LABEL_CONVENTION = "i18n-keys+tenant-inline-override"

#: The deterministic missing-locale fallback order recorded in the artifact (R3.5, design §3):
#: a label with no value for the active locale falls back ``active → en → nl → the canonical key``,
#: never blank. Recorded here (not folklore) so the authoring UI, the serializer, and the frontend
#: ``resolveLabel`` resolve a missing locale the SAME way. The leading ``active`` locale is supplied
#: at render by the caller; the catalog pins the TAIL that is locale-independent (``en`` then ``nl``
#: then the key). Kept as a tuple so a consumer can read the chain off the artifact.
LABEL_FALLBACK_ORDER: tuple[str, ...] = ("en", "nl")


@dataclass(frozen=True)
class LabelKeyScheme:
    """The shipped-label i18n resource-key scheme, recorded IN the artifact (R3.7, design §3).

    The i18n convention is not just a precedence rule — it is also WHERE a shipped label's default
    text lives: a resource key under the frontend ``admin`` namespace, ``membersConfig`` category,
    shaped per field / group / enum option (task 5.1, conforming to ``TRANSLATION_KEY_CONVENTIONS.md``
    + steering ``32``). Recording the scheme on the catalog means a consumer reads the WHOLE i18n
    rule off the artifact (R3.7) — the convention name, the fallback order, AND the key templates —
    rather than re-deriving the key shape from folklore or the frontend resource files.

    The three templates use ``{field_key}`` / ``{group_key}`` / ``{option_value}`` placeholders a
    consumer fills with the canonical (``snake_case``) field key / group key / enum option value —
    the ONE deliberate deviation from the convention's camelCase-keys guidance, because the segment
    IS the stored canonical key/value (translating it would break the key, R3.4; design §3). The
    category path (``membersConfig.field`` …) stays camelCase per convention. Frozen — the scheme is
    a shared constant the frontend seed (task 5.1) and this artifact must agree on byte-for-byte.
    """

    namespace: str
    category: str
    field_template: str
    group_template: str
    enum_template: str

    def field_key(self, field_key: str) -> str:
        """Resolve the resource key for a shipped FIELD label (``admin:membersConfig.field.<key>``)."""
        return self.field_template.format(field_key=field_key)

    def group_key(self, group_key: str) -> str:
        """Resolve the resource key for a shipped GROUP label (``admin:membersConfig.group.<key>``)."""
        return self.group_template.format(group_key=group_key)

    def enum_key(self, field_key: str, option_value: str) -> str:
        """Resolve the resource key for a shipped ENUM OPTION label.

        ``admin:membersConfig.enum.<fieldKey>.<optionValue>`` — the option ``value`` is a stable,
        language-neutral KEY segment, never translated text (R3.4).
        """
        return self.enum_template.format(field_key=field_key, option_value=option_value)


#: The shipped-label resource-key scheme recorded IN the catalog artifact (R3.7, task 5.1 scheme):
#: the frontend ``admin`` namespace, ``membersConfig`` category, and the field / group / enum-option
#: key templates. Single-sourced here so the SAM artifact and the frontend seed (``locales/*/admin.json``
#: + ``membersConfig-translations.test.ts``) read the SAME templates — the rule-5 shared-vocabulary
#: guard (steering 36 / design §6). The frontend test transcribes these templates (no cross-plane
#: import); they must not contradict this constant.
LABEL_KEY_SCHEME = LabelKeyScheme(
    namespace="admin",
    category="membersConfig",
    field_template="admin:membersConfig.field.{field_key}",
    group_template="admin:membersConfig.group.{group_key}",
    enum_template="admin:membersConfig.enum.{field_key}.{option_value}",
)

# ── The resolve-with-precedence rule (task 5.2; design §3, R3.3/R2.2) ──────────────────
#
# The ONE i18n label rule (design §3), implemented as a PURE, locale-independent merge. For a
# given label it layers THREE per-locale sources with a single precedence:
#
#     label[locale] = tenant_inline[locale] ?? resource(key)[locale] ?? fallback(locale)
#
#   * ``tenant_inline`` — the per-language dict a TENANT authored for its own custom field / group /
#     enum-option label (runtime DATA, R3.2). WINS per locale when present.
#   * ``resource`` — the shipped-label i18n-resource values for the item's key (task 5.1's
#     ``admin:membersConfig.*`` namespace), resolved by the CALLER into a ``{locale: text}`` dict
#     (the serializer/edge reads the resource bundle; this pure core does not do I/O). Used per
#     locale when the tenant authored nothing for it.
#   * ``fallback`` — the registry's own inline ``{nl,en}`` dict (``FIXED_FIELDS`` /
#     ``CALCULATED_FIELDS``), kept behind the resource keys in Phase 1 (R3.7). Used per locale when
#     neither a tenant inline value nor a resource value exists.
#
# CRITICAL (R2.2): the rule RETURNS an inline ``{nl, en, …}`` dict — the SAME served shape today,
# so the ``GET /members/field-config`` response contract and the frontend ``resolveLabel`` helper
# are UNCHANGED; only a label's SOURCE changes (resource default ⊕ tenant override), not its shape.
# The merge is PER LOCALE: ``nl`` may come from the tenant inline dict while ``en`` comes from the
# resource layer, in the same returned dict (R3.3 independence).
#
# Phase-1 non-breaking note (R2.1 / the task-4.2 resolver lock): task 5.1 seeded the resource layer
# FROM the registry fallback values for the base ``nl``/``en`` keys, so for a shipped field with no
# tenant override ``resource[locale] == fallback[locale]`` and this rule reproduces the registry's
# inline dict byte-for-byte. The resolver is NOT changed by this task; the rule is the single pure
# source of the precedence, ready for the serializer to apply (design §3 "where it lands").
#
# A locale carries a value only when it is a non-empty string — an empty/blank entry at a tier is
# treated as ABSENT so the next tier supplies that locale (never render blank, R3.5). The set of
# locales in the result is the union of locales present (non-blank) across the three sources, so a
# locale only the tenant authored (e.g. a backfilled ``de``) appears, and a locale only shipped
# (``nl``/``en``) appears — the ``{nl,en,…}`` dict grows with the languages actually present.


def _nonblank(mapping: Mapping[str, str] | None, locale: str) -> str | None:
    """Return ``mapping[locale]`` when it is a present, non-blank string, else ``None``.

    A tier contributes a locale only when it has a real value there; an empty/blank entry is
    treated as ABSENT so the next precedence tier supplies that locale (never render blank, R3.5).
    """
    if not mapping:
        return None
    value = mapping.get(locale)
    if isinstance(value, str) and value.strip():
        return value
    return None


def resolve_label(
    *,
    tenant_inline: Mapping[str, str] | None = None,
    resource: Mapping[str, str] | None = None,
    fallback: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Resolve ONE label to a served inline ``{nl, en, …}`` dict by the precedence rule (R3.3).

    Implements the single i18n rule of design §3 — ``label[locale] = tenant_inline[locale] ??
    resource(key)[locale] ?? fallback(locale)`` — as a PURE, locale-independent merge of three
    ``{locale: text}`` sources. Returns an inline per-language dict (the SAME shape served today,
    so the ``GET /members/field-config`` contract and the frontend ``resolveLabel`` stay unchanged,
    R2.2). The merge is PER LOCALE and INDEPENDENT: each locale is chosen separately, so ``nl`` may
    come from the tenant inline override while ``en`` comes from the resource layer in the same
    returned dict (R3.3).

    A tier contributes a locale only when it holds a non-blank string there; a missing/blank entry
    falls through to the next tier (``tenant_inline`` → ``resource`` → ``fallback``), so a locale
    is never rendered blank when ANY tier can supply it (R3.5). The returned dict's locale set is
    the union of the non-blank locales across the three sources — a tenant-only locale (a
    backfilled ``de``) and a shipped-only locale (``nl``/``en``) both appear, so the ``{nl,en,…}``
    dict grows with the languages actually present. No I/O: the caller resolves the resource bundle
    into the ``resource`` dict; this core only merges.

    Passing no sources yields an empty dict (the degenerate "label with nothing anywhere" case —
    the final frontend ``resolveLabel`` key-fallback then renders the canonical key, never blank).
    """
    locales = set()
    for source in (tenant_inline, resource, fallback):
        if source:
            locales.update(source.keys())

    served: dict[str, str] = {}
    for locale in locales:
        value = (
            _nonblank(tenant_inline, locale)
            or _nonblank(resource, locale)
            or _nonblank(fallback, locale)
        )
        if value is not None:
            served[locale] = value
    return served
