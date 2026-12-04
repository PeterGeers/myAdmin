"""Membership-service WRITE path — RESOLVED field-config surface (split from ``_membership_writes``).

Mixed into ``MembershipService`` via the composed ``WritesMixin`` (re-exported from
``_membership_writes``). Owns the resolved-view reads the presentation-only frontend consumes:
the authenticated staff field config, the public application-form schema, and their serialization
helpers + the scope-dimension vocabulary. Per steering 39 the RAW stored overlay shape is
deliberately never surfaced here — consumers get a resolved domain view. Bodies moved verbatim;
cross-mixin calls (``_serialize_field``, ``_serialize_catalog_option``) resolve at runtime via the
composed service class.
The PUBLIC application-form surface (``get_public_field_config`` + its serializers and
:class:`UnpropagatedVocabularyError`) moved verbatim to
:mod:`._membership_writes_fieldconfig_public` (code-quality-fixes-2026-12-03 task 24) and
is re-exported here, so this module's surface is unchanged.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from sam.members.domain import field_formats
from sam.members.domain._membership_errors import (
    MEMBERSHIP_TYPE_FIELD_KEY,
)
from sam.members.domain._membership_writes_fieldconfig_public import (
    FieldConfigPublicMixin,
    UnpropagatedVocabularyError,
)
from sam.members.domain.field_resolver import (
    FunctionalGroup,
    ResolvedField,
)

logger = logging.getLogger(__name__)


class FieldConfigSurfaceMixin(FieldConfigPublicMixin):
    # ── Resolved field config (design C3 + C8, R2.3/R2.4 — task 3.3) ──────────────────

    def _scope_vocab(self, tenant_id: str) -> dict[str, tuple]:
        """The ``{member_field_key: values}`` map for this tenant's ENABLED scope dimensions.

        S5j (design D1a): built from the injected scope-config provider, keyed by each enabled
        dimension's ``field`` (the member field it binds to — which defaults to, but may differ
        from, the dimension ``key``). Consumed by :meth:`get_field_config` (and the write
        validator) so a scope-dimension-backed overlay ``enum`` sources its dropdown choices
        from ``scope_dimensions.values`` — the single source of truth, no stored duplication.
        Returns an EMPTY map when no provider is wired or the tenant has no enabled dimension
        (→ the resolver behaves exactly as before). Multiple dimensions → multiple entries.
        """
        if self._scope_config_provider is None:
            return {}
        config = self._scope_config_provider.get_scope_config(tenant_id)
        vocab: dict[str, tuple] = {}
        for dim in config.enabled():
            field_key = dim.field or dim.key
            if field_key:
                vocab[field_key] = dim.normalized_values()
        return vocab

    def get_field_config(self, tenant_id: str) -> dict[str, Any]:
        """Return the tenant's resolved field config for the presentation-only frontend.

        Composes the two authoritative domain pieces (the frontend holds NO rules — it
        renders what this returns, R2.3, verify-before-trust):

        1. :meth:`FieldResolver.resolve` — the fixed base ⊕ per-tenant overlay field config
           (design C3), keyed by the verified ``tenant_id`` (never a client-supplied tenant).

        Under the 03b unified enum model (Req 3.3) the ``membership_type`` field carries its OWN
        resolved ``options`` like any other enum — assembled by the ONE
        :meth:`_assemble_field_options` pass, NOT injected from a separate catalog feed. While the
        migration (Task 7) has not yet folded the catalog into the field's options, that seam
        FALLS BACK to the tenant's ACTIVE ``list_membership_types`` catalog (transitional, Req 6.4)
        so a pre-fold deploy still serves a usable vocabulary; the fallback is removed in CONTRACT
        (Task 10.2). There is no standalone ``membership_type_options`` feed — consumers read the
        field's ``options`` from the ``fields`` list, so there is no second source to drift from.

        Returns a JSON-friendly dict (the edge ``json.dumps`` it): the flat ordered ``fields``
        list and the same fields bucketed ``by_group`` (``personal`` / ``membership`` / overlay).
        """
        scope_vocab = self._scope_vocab(tenant_id)
        config = self._field_resolver.resolve(tenant_id, scope_vocab=scope_vocab)

        # ── The ONE selectable-vocabulary assembly seam (design C4 / F8) ──────────────
        # For EVERY field, resolve its canonical `options` from its INJECTED source here —
        # NOT per-kind inside each serializer. `_assemble_field_options` is the single
        # `assembleSelectableOptions` pass the design calls for: the pure `FieldResolver`
        # stays catalog/DB-free, and this read-assembly layer populates reference options
        # (from the injected active-catalog map) and scope options (from the injected
        # `scope_vocab`) uniformly alongside inline enum options. The serializers below
        # consume the ONE `options` this computed — they do not re-branch by kind.
        assembled = {
            f.dotted_key(): self._assemble_field_options(
                f, tenant_id=tenant_id, scope_vocab=scope_vocab
            )
            for f in config.fields
        }

        fields = [
            self._serialize_field(f, field_options=assembled[f.dotted_key()])
            for f in config.fields
        ]
        by_group: dict[str, list[dict[str, Any]]] = {}
        for field_payload in fields:
            by_group.setdefault(field_payload["group"], []).append(field_payload)

        return {
            "tenant_id": config.tenant_id,
            "fields": fields,
            "by_group": by_group,
            # The tenant's functional (display) group catalog (R4.9). The modals + view contexts
            # SECTION the resolved field set by these (design C-SURFACE): each section is a
            # `functional_groups` entry, ordered by `order`. A field whose `functional_group` is
            # not in this catalog falls back to a default section at render (Property 7). Empty
            # when the tenant authored no catalog — the modals then group by the base defaults.
            "functional_groups": [
                self._serialize_functional_group(g) for g in config.functional_groups
            ],
            # The tenant's ENABLED scope dimensions (e.g. region + its allowed values). The Add/
            # Edit modal's scope control + the table's region filter read their option list from
            # this array (frontend `ScopeDimension` shape). Same source as `_scope_vocab`, so the
            # dropdown and the write-validator's allowed set stay in lockstep. Empty when the
            # tenant has no enabled dimension (or no provider is wired).
            "dimensions": self._serialize_scope_dimensions(tenant_id),
            # NOTE (03b BU-3, Req 3.3): the standalone ``membership_type_options`` feed is DROPPED.
            # Under the unified enum model the ``membership_type`` field carries its OWN options
            # (served via ``_assemble_field_options`` into the field's ``options`` like any other
            # enum — no per-kind catalog injection, no separate feed). Consumers read the field's
            # ``options`` from the ``fields`` list; there is no second source to drift from it.
            # The tenant-level default rows-per-page (Phase 2 step (a) — the former
            # `view_contexts.page_size` re-home, R2.1/R1.2). Sourced from the injected
            # DefaultPageSizeProvider (the projection reader's `config#fields`
            # `default_page_size` scalar in production, a StaticDefaultPageSizeProvider in
            # tests), keyed by the verified tenant_id. After Phase 2 step (c) the `view_contexts`
            # array is gone (the SPA stopped reading it in step (b)); `default_page_size` is now
            # the sole pagination home the module serves. The new SPA resolves pagination as
            # `userPreference ?? default_page_size ?? platformDefault`. Empty-is-valid (R2.4): a
            # tenant that authored no default surfaces `None` here — the renderer then applies the
            # per-user preference and finally the platform table-toolkit default (today's
            # behaviour when a `view_context.page_size` was null). Presentation-only: the module
            # serves it, enforces nothing off it (mirrors `mail_enabled`).
            "default_page_size": self._default_page_size_provider.get_default_page_size(
                tenant_id
            ),
            # The tenant's mail-enabled gate flag (pivot-output-actions R0/R1 task 1.3, design
            # §6.3). Sourced from the injected MailGateProvider — in production the projection
            # reader's `config#mail` row (the per-tenant "mail-enabled / SES-certified"
            # onboarding gate the tenant-admin module writes to MySQL `parameters` and projects
            # one-directionally; a Lambda NEVER queries MySQL for it, ADR 0005/0006), a
            # StaticMailGateProvider in tests. FAIL-CLOSED (R0): `False` when no provider is
            # wired, the row is absent, or the flag is not explicitly projected `True`. The SPA
            # reads it to decide whether to OFFER the mail output actions (R1–R5) — the Mail
            # compose action / send path is only offered when `mail_enabled` is true; otherwise
            # the action is hidden with the shared degradation reason (mirrors how `canExport`
            # gates the result-actions slot). Presentation-only: the module serves it; the
            # worker/send path re-checks the gate server-side regardless (design §9).
            "mail_enabled": self._mail_gate_provider.is_mail_enabled(tenant_id),
            # The AUTHORITATIVE config#mail body for the typed Mail authoring form (spec 02 task
            # 7.1 fix). Sourced from the injected MailConfigProvider — in production the projection
            # reader's config#mail row (get_mail_config), a StaticMailConfigProvider in tests. The
            # typed Mail function (MembersMailConfigEditor) LOADS its initial values from this so it
            # reads the SAME source it writes (PUT /members/config/mail) — NOT the legacy MySQL
            # members.* params, which are SAM-owned/retired now (a saved mail_reply_to_default,
            # SAM-only net-new, would read back blank from MySQL). Reader-shaped body: mail_enabled
            # / mail_local_part / mail_certified always present; mail_domain / mail_reply_to_default
            # / consent_notice only when authored. Empty-is-valid / fail-closed (a missing row →
            # the safe minimal body). Presentation-only: the module serves it; the write path and
            # the pivot `mail_enabled` gate enforce server-side regardless.
            "mail_config": self._mail_config_provider.get_mail_config(tenant_id),
            # The DELIVERED/LOADED status of this tenant's projected config#* rows (Phase 0
            # step 3, impact-analysis §2 / risk #6). A map {config_id: version|None} sourced
            # from the injected ConfigStatusProvider — in production the projection reader's
            # per-row `version` (the monotonic value the one-directional write + the
            # version-bump-trap fix advance; a config PRESENT with a version is DELIVERED and
            # is what the module LOADS), a StaticConfigStatusProvider in tests. A `None` version
            # means that config has NEVER been projected for the tenant ("not yet delivered").
            # Presentation-only: the authoring UI compares each version to the source param's
            # own revision to render a delivered / stale / not-yet-delivered indicator; the
            # module enforces nothing off it (mirrors `mail_enabled`).
            # Empty-is-valid: an unconfigured tenant yields all-None, never a crash.
            "config_status": dict(
                self._config_status_provider.get_config_status(tenant_id)
            ),
            # The PLATFORM-DEFINED set of field-format checker tokens a tenant may attach to a
            # field's `format.checker` (spec 11 S4/R3.3, task 1.3). Served straight from the SAM
            # `field_formats` registry (`EMAIL`, `IBAN` today) so the Application Form Builder's
            # format dropdown is always in lockstep with the platform registry and never drifts
            # from a hand-maintained client-side mirror. Sorted for a stable, deterministic order
            # (the registry itself is an unordered set). Presentation-only: the module serves it;
            # the config-write path is the authoritative gate that a `format.checker` is a known
            # token (R8.1b) — the frontend dropdown is convenience, never the only guard.
            "field_format_tokens": sorted(field_formats.known_tokens()),
            # The FORM's own public slug + the tenant's SAM-owned public slug PREFIX, both read
            # off the SAME `config#fields` row (slug-prefix SAM-owned). Surfaced here so the
            # Application Form Builder can DISPLAY the resolved public address and gate Publish
            # (`slug`), and the admin can see/edit the ownership stem every slug must sit under
            # (`public_prefix`, SEC-4). Both come from the injected form-slug provider — a stable
            # indirection over a fresh projection reader in production (its `get_form_slug` /
            # `get_public_prefix` read `config#fields`), `None` in a service built without one.
            # Empty-is-valid: a tenant that has authored neither surfaces `None` for both (the
            # builder then states "no public address yet" / "no prefix configured"). Presentation-
            # only: the module serves them; the author Change-Ops (`set_form_slug` /
            # `set_public_prefix`) and the SEC-4 rule enforce server-side regardless.
            "slug": self._form_slug(tenant_id),
            "public_prefix": self._public_prefix(tenant_id),
            # Publish-state scalars (Round 3 Defect 4) — `published_version` / `published_at` from
            # the SAME `config#fields` row, so the builder's `everPublished` is true after a publish
            # and "Draft has unpublished changes" can clear. Resolved scalars only (steering 39);
            # absent keys → `None` (never published).
            **self._published_state(tenant_id),
            # NOTE (spec 03 task 5.3, steering 39 guard): the RAW stored `config#fields` overlay
            # (`fields` / `overrides` / `fixed_overrides` / `functional_groups`, dotted
            # `{group}.{key}` keys) is DELIBERATELY NOT surfaced here. The raw storage shape MUST
            # NOT cross the repository boundary into an API response (steering 39 / R2.3 / R3) —
            # serving `field_overlay` was the root cause of the partial-overlay-overwrites-full-
            # record drift (`.kiro/specs/Members/root-cause-analysis.md`): the frontend seeded a
            # whole overlay object and PUT it back whole. Under the Change-Op model (spec 03, C3)
            # the authoring editors seed from the Flat_View above (`fields` / `by_group` /
            # `functional_groups`, each resolved field carrying its four application attributes via
            # `_serialize_field`) and WRITE by domain identity (Change-Ops), never reconstructing a
            # storage key. The raw reader (`get_raw_fields_overlay`) remains an INTERNAL helper —
            # used only by the Change-Op CRUD service's validate-and-place step — and is never
            # exposed on the API/cross-boundary path.
        }

    def _form_slug(self, tenant_id: str) -> str | None:
        """The tenant's stored application-form ``slug`` (``config#fields.slug``), or ``None``.

        Read through the injected form-slug provider (a stable indirection over a fresh projection
        reader in production — its ``get_form_slug`` reads ``config#fields``). Fail-safe: no
        provider, no ``get_form_slug``, or a read fault all resolve to ``None`` (the builder then
        states the form has no public address yet). Presentation-only — the author Change-Op is the
        authoritative write.
        """
        provider = getattr(self, "_form_slug_provider", None)
        if provider is None or not hasattr(provider, "get_form_slug"):
            return None
        try:
            value = provider.get_form_slug(tenant_id)
        except Exception:
            return None
        return value if isinstance(value, str) and value.strip() else None

    def _published_state(self, tenant_id: str) -> dict[str, Any]:
        """``{"published_version", "published_at"}`` for the staff field-config read (else ``None``).

        Read through the injected form-slug provider's ``get_published_state`` (the projection
        reader in production). Fail-safe: no provider / no method / a read fault → both ``None``.
        """
        state: Mapping[str, Any] = {}
        provider = getattr(self, "_form_slug_provider", None)
        if provider is not None and hasattr(provider, "get_published_state"):
            try:
                state = provider.get_published_state(tenant_id) or {}
            except Exception:
                state = {}
        return {
            "published_version": state.get("published_version"),
            "published_at": state.get("published_at"),
        }

    def _public_prefix(self, tenant_id: str) -> str | None:
        """The tenant's SAM-owned public slug ``prefix`` (``config#fields.public_prefix``), or None.

        Read through the SAME injected form-slug provider (its ``get_public_prefix`` reads
        ``config#fields`` — slug-prefix SAM-owned). Fail-safe to ``None`` on no provider / no method
        / a read fault (the admin screen then shows "no prefix configured"). Presentation-only — the
        author Change-Op (``set_public_prefix``) + the SEC-4 rule enforce server-side.
        """
        provider = getattr(self, "_form_slug_provider", None)
        if provider is None or not hasattr(provider, "get_public_prefix"):
            return None
        try:
            value = provider.get_public_prefix(tenant_id)
        except Exception:
            return None
        return value if isinstance(value, str) and value.strip() else None

    def _serialize_scope_dimensions(self, tenant_id: str) -> list[dict[str, Any]]:
        """Project the tenant's ENABLED scope dimensions into the frontend `dimensions` shape.

        The Add/Edit modal's region control + the table's region filter read their option list
        from ``FieldConfig.dimensions`` (a ``[{key, label, enabled, values}]`` array — see the
        frontend ``ScopeDimension`` type). Sourced from the SAME injected scope-config provider
        that feeds :meth:`_scope_vocab` (``scope_dimensions.values`` is the single source of
        truth), so the dropdown values and the write-validator's allowed set can never diverge.
        Empty when no provider is wired or the tenant has no enabled dimension.
        """
        if self._scope_config_provider is None:
            return []
        config = self._scope_config_provider.get_scope_config(tenant_id)
        return [
            {
                "key": dim.key,
                "label": dict(dim.label),
                "enabled": bool(dim.enabled),
                "values": list(dim.normalized_values()),
            }
            for dim in config.enabled()
        ]

    @staticmethod
    def _serialize_functional_group(group: FunctionalGroup) -> dict[str, Any]:
        """Project a :class:`FunctionalGroup` (display-section) catalog entry to pure JSON (R4.9).

        Carries the section ``key``, its bilingual ``{nl,en}`` ``label`` (the section heading the
        modals render), and its ``order`` (the section sort). Presentation-only — the frontend
        sections by it; the module enforces nothing off it.
        """
        return {
            "key": group.key,
            "label": dict(group.label),
            "order": int(group.order),
        }

    def _assemble_field_options(
        self,
        field: ResolvedField,
        *,
        tenant_id: str,
        scope_vocab: Mapping[str, Sequence[str]],
    ) -> list[dict[str, Any]] | None:
        """The ONE selectable-vocabulary assembly pass (design C4 / F8, R2.1/R2.6).

        Resolves a field's canonical ``options`` from its DECLARED SOURCE at this single
        read-assembly point — the ``assembleSelectableOptions`` the design pins — so every
        consumer (the staff :meth:`_serialize_field` and the public
        :meth:`_public_field_options`) reads the ONE ``options`` this computed and NONE branches
        by field kind. The three sources are the ONLY per-kind decision, and all are INJECTED
        (the pure :class:`FieldResolver` reads no catalog/DB):

        - **membership_type** (03b BU-3, Req 3.3): the FIELD's OWN resolved rich
          :class:`EnumOption`s (``{value, label, allowed, order?}``) — "reference" is now a feature
          ON the field, so its vocabulary is served from the field itself via the same enum
          serializer the inline-enum branch uses, NOT injected from a separate catalog. The
          transitional active-catalog fallback was REMOVED in CONTRACT (Task 10.5) once the fold
          was verified; the field's own options are the only source (a reference with zero options
          yet is a legitimately-empty source → ``None``).
        - **scope-backed** (an overlay enum whose key is bound to a tenant scope dimension — its
          key is present in the injected ``scope_vocab``): the dimension's values projected to
          rich ``{value, label}`` options. ``scope_vocab`` / ``scope_dimensions.values`` is the
          single source of truth, so a scope dropdown needs no duplicated inline vocabulary.
        - **inline enum**: the field's own rich :class:`EnumOption`s (``{value, label, roles?}``),
          sourced purely by the resolver — unchanged.

        Returns ``None`` for a field that declares no selectable source. There is deliberately NO
        ``field.choices`` fallback here (F9/F10): a bare value list is not a canonical source —
        after the C7 backfill / C5 reader collapse every live selectable row carries ``options``.

        **Fail-loud on the ASYMMETRY ONLY (task 9 / C6, Property 3, R2.3/R2.6).** When a field's
        DECLARED source EXISTS but its vocabulary did NOT propagate into ``options``, this seam
        raises :class:`UnpropagatedVocabularyError` — the UNIFORM boundary, no per-kind exemption,
        no silent fallback/empty-list/coercion. The only structural asymmetry reachable here is an
        **inline enum carrying a declared bare ``choices`` vocabulary that resolved to no
        ``options``** (an un-migrated / bare-``choices`` legacy row, or an enum with no inline
        options after the C5/C7 collapse). It is NOT raised for a legitimately empty/absent source
        (G5): a scope dimension with zero values yet, a newly-created not-yet-populated field (no
        declared source at all → ``None``), or a reference whose catalog correctly populates (or
        is simply empty — zero active types yet) — all valid in-progress states.
        """
        # membership_type — serve the FIELD's OWN inline options, NOT a catalog injection (03b
        # BU-3, Req 3.3 / CONTRACT Task 10.5). Under the unified enum model "reference" is a
        # feature ON the field: its vocabulary lives in the field's own resolved `options` (each
        # `{value, label, allowed, order?}`), read straight off the field via the SAME enum
        # serializer the inline-enum branch uses below — one assembly pass, no per-kind catalog
        # injection. The `allowed`/`order` keys the migration folded in ride through unchanged.
        # The transitional active-catalog fallback was removed with the catalog (Task 10.5); a
        # reference with zero options yet is a legitimately-empty source (G5) → `None`.
        if field.dotted_key() == MEMBERSHIP_TYPE_FIELD_KEY:
            if field.options:
                return [self._serialize_enum_option(o) for o in field.options]
            return None

        # scope-backed — project the injected scope dimension's values to rich options. The key
        # ∈ scope_vocab is the SAME discriminator the resolver uses for a scope-dimension-backed
        # enum, so inline-options fields (which are NOT in scope_vocab) still resolve inline. An
        # EMPTY dimension (zero values yet) is a legitimately-empty source (G5), NOT the asymmetry
        # — project the (possibly empty) list; do not raise.
        if field.key in scope_vocab:
            return [{"value": str(v), "label": {}} for v in scope_vocab[field.key]]

        # inline enum — the field's own rich options, sourced purely by the resolver. Reuses the
        # catalog mixin's enum serializer (resolved at runtime on the composed service class, same
        # as the other cross-mixin calls here) so the {value,label,roles?} shape is identical.
        if field.options:
            return [self._serialize_enum_option(o) for o in field.options]

        # ── The ASYMMETRY (task 9 / C6, uniform fail-loud) ───────────────────────────────
        # A field whose DECLARED inline vocabulary (`choices`) is PRESENT but did NOT propagate
        # into `options` — the un-migrated / bare-`choices` legacy row (and the enum-with-no-
        # inline-options-after-migration case). This is NOT a scope/reference source (handled
        # above) and NOT a legitimately sourceless field (no `choices` either). It is the
        # asymmetry: raise LOUD + caller-safe, never degrade to an empty list / a `choices`
        # fallback. G5: a field with NO declared vocabulary at all falls through to `None` below.
        if field.choices:
            raise UnpropagatedVocabularyError(
                tenant_id, field.dotted_key(), kind="inline-enum"
            )

        # No selectable source declared (a plain string/number field, or a not-yet-populated
        # field with no `options` and no `choices`) → legitimately sourceless (G5), `None`.
        return None
