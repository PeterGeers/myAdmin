"""Membership-service WRITE path — the PUBLIC application-form field-config surface.

Split out of :mod:`sam.members.domain._membership_writes_fieldconfig`
(code-quality-fixes-2026-12-03 task 24): the seam-a/c READ side of the public intake. Owns
the applicant-facing schema the published form fetches BEFORE submit
(:meth:`FieldConfigPublicMixin.get_public_field_config`), its per-field serializers, and
:class:`UnpropagatedVocabularyError` — the uniform fail-loud asymmetry boundary that the
public path catches PER FIELD to bound the blast radius (design C6).

``FieldConfigSurfaceMixin`` subclasses :class:`FieldConfigPublicMixin`, so the composed
``WritesMixin`` MRO — and therefore ``MembershipService``'s public surface — is unchanged.
Bodies moved verbatim; cross-mixin calls (``_assemble_field_options``,
``_serialize_enum_option``) resolve at runtime via the composed service class. Per steering 39
the RAW stored overlay shape is deliberately never surfaced here.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sam.members.domain._membership_writes_validation import (
    effective_application_required,
)
from sam.members.domain.applicant_locale import (
    SUPPORTED_LOCALES,
)
from sam.members.domain.field_resolver import (
    ResolvedField,
)

logger = logging.getLogger(__name__)


class UnpropagatedVocabularyError(ValueError):
    """A selectable field DECLARED a source that exists but its vocabulary did NOT propagate
    into ``options`` — the ASYMMETRY (spec 03a, design C6 / Property 3, R2.3/R2.6).

    This is the UNIFORM fail-loud boundary of the one read-assembly seam
    (:meth:`FieldConfigSurfaceMixin._assemble_field_options`): fired when a field declares a
    selectable vocabulary that SHOULD have populated ``options`` but did not — an un-migrated /
    bare-``choices`` legacy row, or an enum with a declared inline vocabulary that resolved to no
    canonical ``options`` after the C5/C7 collapse. It fires on the ASYMMETRY ONLY and is UNIFORM
    across kinds — there is NO per-kind exemption and NO silent fallback, empty-list substitution,
    or shape coercion (the retired F1/F3/F9/F10 fallbacks).

    It does NOT fire on a source that is legitimately empty/absent-by-design (G5): a scope
    dimension with zero values yet, a newly-created not-yet-populated field (no declared source at
    all), or a reference whose catalog correctly populates ``options`` (or is simply empty — zero
    active types yet). Those stay valid in-progress states that return ``None`` from the seam.

    Subclasses :class:`ValueError` so the edge's generic handler maps it to a caller-safe 500 with
    a stable code + correlation id (steering 30): the message is GENERIC and echoes NO internal
    detail; the diagnosable specifics (tenant + field dotted key) are recorded on :attr:`detail`
    for the SERVER-side log line, never returned to the client.

    Each instance carries its OWN :attr:`correlation_id` (a uuid4 minted at raise time). On the
    PUBLIC application path (design C6 "Blast-radius policy") the serializer CATCHES this per-field,
    drops the one offending field, and emits an error log + metric + alert keyed by THIS id — so
    the client-visible "field absent" and the server-side diagnostic :attr:`detail` are joined by a
    single correlation id a platform operator can quote (steering 30). On the STAFF path the error
    PROPAGATES unchanged (the editor is where a config bug must surface loudly).
    """

    def __init__(self, tenant_id: str, dotted_key: str, kind: str):
        #: A SHORT, caller-free diagnostic (tenant + field key + which source) for the server-side
        #: log line under the correlation id. NOT surfaced to the client.
        self.detail = (
            f"tenant={tenant_id!r} field={dotted_key!r} declared_source={kind} "
            f"resolved to empty options (asymmetry)"
        )
        self.dotted_key = dotted_key
        #: A stable per-raise correlation id. The public-path drop log/metric/alert and the
        #: server-side :attr:`detail` are keyed by this SAME id (design C6), so one alert line
        #: ties to the exact dropped field without echoing internals to the client.
        self.correlation_id = uuid.uuid4().hex
        super().__init__(
            "a selectable field declares a vocabulary source that did not resolve to any "
            "options (config bug — the field's declared source failed to propagate)"
        )


class FieldConfigPublicMixin:
    def get_public_field_config(self, tenant_id: str) -> dict[str, Any]:
        """Return the PUBLIC application form's field schema for ``tenant_id`` (R5.1–R5.3).

        The read side of the public intake (design §5 / §2.1 / seam a/c): the config-driven
        contract the public form (frontend Phase 9) fetches BEFORE submit so it can render without
        a hand-coded field list. It is the application-facing counterpart to
        :meth:`get_field_config` (the authenticated, full staff schema), but trusted for nothing
        and narrowed to exactly what an applicant may see:

        1. **Resolve the field set** via the SAME :class:`FieldResolver` (fixed base ⊕ per-tenant
           overlay), keyed by the verified ``tenant_id`` (never a client value) — scope-sourced
           enum choices honoured via :meth:`_scope_vocab`, exactly as the staff read.
        2. **Filter to the application-SELECTED fields (R5.1/R5.2).** ONLY fields the tenant marked
           ``application_visible`` are exposed; every unselected field — a staff-only field, an
           unselected ``membership`` field, or any internal attribute — is omitted, so the public
           schema can never leak a field the tenant did not put on the form.
        3. **Attach, per exposed field (R5.3),** what the renderer needs and NOTHING it needs to
           enforce (the server stays authoritative, R6.6): ``type``, i18n ``label{nl,en}``,
           ``functional_group``, ``order``, ``show_when`` (so a conditional field is only shown
           when its condition holds), the **application-required** flag as ``required`` (R4b.6 —
           the form's requiredness, NOT the staff ``required``), the enum **application SUBSET**
           as the field's ``choices`` (via :func:`application_subset_choices`, R4a.2 — a
           subsetted field exposes ONLY the public-safe values, back-compatibly the full set when
           none is declared), and the declarative ``format`` token (``{checker, params}``, R7.1)
           when the field carries one.

        The returned dict is the **200** body's ``data`` (design §3.1): ``fields`` (the ordered,
        filtered list), ``locales`` (the applicant locale selector's options, R6b — the renderer
        picks each label's language from the chosen locale, defaulting ``nl``), and ``notice``
        (the tenant's CURRENT versioned consent-notice version the form shows + the submit stamps,
        D26/R12.1a — resolved server-side via the consent-notice seam; ``None`` when the tenant
        authored none, empty-is-valid R12.1c).

        **Scope boundary (task 4.1):** this is the schema read only. The tenant-readiness GATE
        (D15/R5.4 — refuse with a neutral 409 when the tenant has no certified sender) is task 4.2
        and wraps this; the handler-layer HTTP shaping / slug resolution is the public edge
        (tasks 1.x). This method is the unit of work: the authoritative, filtered public schema.
        """
        scope_vocab = self._scope_vocab(tenant_id)
        config = self._field_resolver.resolve(tenant_id, scope_vocab=scope_vocab)

        # ── Per-consumer blast-radius split (design C6 "Blast-radius policy", task 9) ─────
        # The PUBLIC application path must NEVER let one misconfigured field black out a whole
        # tenant's form. So, unlike the STAFF read (`get_field_config`, where the seam's
        # `UnpropagatedVocabularyError` propagates and the editor surfaces the bug loudly), the
        # public assembly is PER-FIELD: a field whose declared source did not propagate (the
        # asymmetry) is DROPPED from the served schema and an error LOG + METRIC + ALERT is
        # emitted (keyed by the error's correlation id), while every sibling field is still
        # assembled and the page is still served. The catch is PER-FIELD on purpose — field A
        # raising must not skip fields B/C.
        fields: list[dict[str, Any]] = []
        for f in config.fields:
            # R5.1/R5.2: expose ONLY application-selected fields — nothing the tenant did not
            # put on the public form (no staff-only / unselected field, no internal attribute).
            if not f.application_visible:
                continue
            try:
                # The SAME ONE `options` the read-assembly seam (design C4 / F8) populated for the
                # staff read — the public serializer consumes it and then applies the R3.2 subset
                # FILTER, so both reads resolve the same vocabulary from the same assembly point.
                field_options = self._assemble_field_options(
                    f, tenant_id=tenant_id, scope_vocab=scope_vocab
                )
                fields.append(
                    self._serialize_public_field(f, field_options=field_options)
                )
            except UnpropagatedVocabularyError as exc:
                # Bounded blast radius (C6): DROP this one field, keep serving the page. Record the
                # drop as an operator ALERT keyed by the error's correlation id so the full
                # server-side `detail` (tenant + dotted key) is recoverable for triage WITHOUT
                # leaking anything to the applicant (steering 30) — the field is simply absent.
                self._alert_public_field_dropped(tenant_id, exc)
                continue

        return {
            "tenant_id": config.tenant_id,
            "fields": fields,
            # The tenant's functional-group DISPLAY CATALOG (spec 13 R2): the resolved
            # `{key, label, order}` for every authored group, so the public renderer orders
            # SECTIONS by the admin-authored group `order` (the `#10/#20/...` sequence used
            # everywhere else in the product) and shows the authored group LABEL — NOT a
            # heading derived from the group key and NOT an order guessed from `min(field.order)`.
            # This is a RESOLVED view (steering 39): the already-ordered `FunctionalGroup`
            # value objects the resolver produced (sorted by `(order, key)`), projected to the
            # minimal wire shape the form needs. Empty list when the tenant authored no catalog
            # (empty-is-valid) — the renderer then falls back to key-derived headings + its
            # deterministic default ordering.
            "functional_groups": [
                {
                    "key": g.key,
                    "label": dict(g.label) if g.label else {},
                    "order": int(g.order),
                }
                for g in config.functional_groups
            ],
            # The applicant locale selector's options (R6b). The renderer selects each field's
            # label language from the applicant's chosen locale, defaulting to `nl` (R5.3/R6b.1).
            "locales": list(SUPPORTED_LOCALES),
            # The tenant's CURRENT versioned consent notice (D26/R12.1a). The form shows the
            # notice TEXT and the submit stamps THIS server-resolved version (never a client
            # value). The FULL notice `{version, text}` is sourced from the consent-notice seam
            # (`get_consent_notice`) so the published form has the localized body to render + have
            # the applicant accept — without it consent is posted empty and the backend hard-
            # rejects with 422 CONSENT_REQUIRED (Round-2 Defect 2). `text` is `{locale: body}`
            # read off the `config#mail` row; the raw storage item never crosses the boundary
            # (steering 39) — only `{version, text}` is surfaced. Empty-is-valid (R12.1c): a
            # tenant that authored no well-formed notice surfaces `{"version": None}` exactly as
            # before — the affirmative consent is still required + recorded by `create_application`.
            "notice": self._resolve_public_notice(tenant_id),
            # Publish-state (Round 3 Defect 4): `published_version` only, so `_next_published_version`
            # (`ApplicationPublishService`, which reads this SAME public view) advances from the
            # persisted value instead of always computing 1. Absent when never published
            # (empty-is-valid) — `published_at` is admin-facing metadata, not part of the public
            # schema, and stays on the staff read only.
            "published_version": self._published_state(tenant_id).get(
                "published_version"
            ),
        }

    def _resolve_public_notice(self, tenant_id: str) -> dict[str, Any]:
        """Resolve the PUBLIC consent notice `{version, text}` served to the form (R12.1a/R12.1c).

        Sourced from the injected consent-notice seam. The seam's concrete provider is the
        DynamoDB-backed projection reader, which exposes the FULL notice via `get_consent_notice`
        (`{"version", "text"} | None`, the `config#mail` read authority); when present that full
        notice is surfaced so the published form can render the localized `text` the applicant
        accepts (Round-2 Defect 2 fix).

        Provider selection (full vs version-only) is by DUCK-TYPING, mirroring the seam's existing
        `get_consent_notice_version` contract (`consent_notice.ConsentNoticeProvider`):

        - If the provider exposes `get_consent_notice`, call it. A well-formed `{version, text}`
          is surfaced whole; `None` (empty-is-valid) falls back to the version-only shape below.
        - Otherwise (a provider that only satisfies the version-only Protocol, e.g. the static
          test provider / the Round-1 stamp seam) resolve `get_consent_notice_version` and serve
          `{"version": ...}` exactly as before — no `text` key, no behaviour change.

        Steering 39: only the resolved `{version, text}` domain view crosses the boundary — never
        the raw `config#mail` item.
        """
        provider = self._consent_notice_provider
        get_full = getattr(provider, "get_consent_notice", None)
        if callable(get_full):
            notice = get_full(tenant_id)
            if isinstance(notice, Mapping) and notice.get("version") is not None:
                return {"version": notice.get("version"), "text": notice.get("text")}
        # Version-only fallback (empty-is-valid / provider without the full-notice method): serve
        # the pinned version alone, exactly the pre-Round-2 shape.
        return {"version": provider.get_consent_notice_version(tenant_id)}

    def _serialize_public_field(
        self,
        field: ResolvedField,
        *,
        field_options: Sequence[Mapping[str, Any]] | None,
    ) -> dict[str, Any]:
        """Project an application-SELECTED :class:`ResolvedField` to the PUBLIC schema (R5.3).

        The public, applicant-facing counterpart to :meth:`_serialize_field`: it carries ONLY what
        the renderer needs and deliberately OMITS the staff-only attributes (``visible`` /
        ``origin`` / ``provenance`` / ``scope`` / ``member_number_format``) so the public contract
        never leaks internal field state. Per R5.3 it emits:

        - ``key`` (the dotted key the form flattens/un-flattens by) / ``group`` (storage bucket) /
          ``type`` / i18n ``label{nl,en}`` / ``functional_group`` (the display section) / ``order``;
        - ``required`` — :func:`effective_application_required`: the sole public-form rule —
          ``application_required`` OR a public identity key (server-stamped keys never required);
          the platform ``required`` floor is NOT unioned in (R6, "the form is the boss");
        - ``show_when`` (R4.12) when present — so the form renders/validates a conditional field
          only when actually shown (mirrored authoritatively server-side);
        - ``options`` — the ONE canonical vocabulary the read-assembly seam (design C4 / F8)
          populated (``field_options``) with the enum **application SUBSET FILTER applied**
          (R4a.2/R3.2): the subset narrows the seam's ``options`` down to the public-safe values
          for ANY selectable kind uniformly (``membership_type`` reference, scope, or inline
          enum) — ``None`` for a non-choice field. The subset FILTER is the only projection left;
          the per-kind branch and the ``field.choices`` fallback are retired (F10). Fail-loud if a
          subset entry is not in the seam's vocabulary (R4a.4);
        - ``format`` — the declarative validator token ``{checker, params}`` (R7.1) when the field
          carries one, so the form can mirror the checker client-side (server authoritative).
        """
        payload: dict[str, Any] = {
            "key": field.key,
            "group": field.group,
            "type": field.type.value,
            # PUBLIC-FORM requiredness: the sole-rule RENDER authority (task 23.1). The engine's
            # PUBLIC enforcement is pruned to the same rule separately (task 23.1b) so the two agree.
            "required": effective_application_required(field),
            "label": dict(field.label),
            "functional_group": field.functional_group or field.group,
            "order": int(field.order),
        }
        if field.show_when is not None:
            payload["show_when"] = dict(field.show_when)

        payload["options"] = self._public_field_options(
            field, field_options=field_options
        )

        if field.format is not None:
            # The declarative field validator token (R7.1): a `{checker, params}` the form mirrors
            # client-side. Pure data — the checker callable lives in the registry (field_formats),
            # the server remains the authoritative enforcer (task 3.4).
            payload["format"] = {
                "checker": field.format.checker,
                "params": dict(field.format.params),
            }
        return payload

    def _public_field_options(
        self,
        field: ResolvedField,
        *,
        field_options: Sequence[Mapping[str, Any]] | None,
    ) -> list[Any] | None:
        """The exposed public option list — the seam's ONE ``options`` with the SUBSET FILTER (R4a.2).

        Consumes ``field_options`` — the single canonical vocabulary the read-assembly seam
        (design C4 / F8, :meth:`_assemble_field_options`) populated from the field's declared
        source (active catalog for ``membership_type``, scope-dimension values for a scope-backed
        field, or the inline enum's rich options). This serializer NO LONGER branches by field
        kind and NO LONGER reads ``field.choices`` as a fallback vocabulary source (F10): it
        applies ONLY the R3.2 public-SUBSET FILTER — a legitimately different projection that
        narrows the seam's vocabulary down to the tenant's declared ``application_choices``.

        Returns ``None`` for a non-selectable field (no seam vocabulary). Otherwise returns the
        seam options narrowed to the subset, with the staff-only ``roles`` gate dropped from the
        public contract. When no subset is declared (``application_choices is None``) every option
        is offered (back-compatible default, R4a.2).

        Fail-loud (R4a.4): a declared subset entry that is NOT in the seam's vocabulary is a config
        bug and raises :class:`OverlayError` (caller-safe — keyed by the field's dotted key, no
        internal detail leaked), so a broken subset surfaces here rather than exposing an off-list
        value. This preserves the subset-⊆-vocabulary discipline uniformly for every kind.
        """
        # No selectable source populated by the seam → no option list (a non-choice field, or a
        # field whose declared source did not propagate — the latter is the asymmetry task 9/C6
        # strengthens into a loud error at the seam).
        if field_options is None:
            return None

        subset = field.application_choices
        if subset is None:
            # No subset declared → the full seam vocabulary, roles dropped (back-compatible).
            return [self._public_option(o) for o in field_options]

        # Fail-loud: the subset MUST be ⊆ the seam vocabulary (R4a.4). A dangling entry is a
        # config bug, surfaced caller-safe (dotted key only), never a silently off-list value.
        vocabulary = {str(o.get("value")) for o in field_options}
        dangling = [v for v in subset if v not in vocabulary]
        if dangling:
            from sam.members.domain.field_resolver import OverlayError

            offenders = ", ".join(repr(v) for v in dangling)
            raise OverlayError(
                {
                    field.dotted_key(): (
                        f"application_choices subset entr"
                        f"{'y' if len(dangling) == 1 else 'ies'} {offenders} "
                        f"not in the field's resolved options (R4a.4)"
                    )
                }
            )
        allowed = set(subset)
        return [
            self._public_option(o)
            for o in field_options
            if str(o.get("value")) in allowed
        ]

    @staticmethod
    def _public_option(option: Mapping[str, Any]) -> dict[str, Any]:
        """Project ONE seam option to its PUBLIC shape: drop the staff-only ``roles`` gate (R4a).

        The seam's canonical option carries ``{value, label, order?, roles?}``; the public form
        contract never exposes the value-level ``roles`` gate (a STAFF concern). Everything else
        (``value`` / i18n ``label`` / the reference ``order``) rides through unchanged, so the
        public read is the SAME vocabulary the staff read serializes, minus ``roles``.
        """
        return {k: v for k, v in option.items() if k != "roles"}

    @staticmethod
    def _alert_public_field_dropped(
        tenant_id: str, error: UnpropagatedVocabularyError
    ) -> None:
        """Record the PUBLIC-path drop of one asymmetric field as an operator ALERT (C6, task 9).

        The public application serializer caught :class:`UnpropagatedVocabularyError` for ONE field
        (its declared vocabulary source did not propagate) and dropped that field so the page is
        still served (bounded blast radius, design C6 "Blast-radius policy"). This emits the
        accompanying error LOG + METRIC + ALERT.

        Mechanism (matches the SAM plane's existing operator-alert channel —
        ``MailSendWorker._operator_alert_no_recipients``): a single ``logger.error`` carrying a
        STABLE, greppable marker (``OPERATOR_ALERT CONFIG_FIELD_UNPROPAGATED``) that a CloudWatch
        metric filter / alarm subscribes to — no SNS client is wired on this unauthenticated public
        plane. The line carries the error's ``correlation_id`` and its server-side ``detail``
        (tenant + dotted field key) so the drop is triage-able under that one id. Nothing here is
        returned to the applicant; the client only sees the field absent (steering 30)."""
        logger.error(
            "OPERATOR_ALERT CONFIG_FIELD_UNPROPAGATED: tenant %r public field %r dropped from the "
            "application form — its declared vocabulary source did not propagate into options "
            "(config bug). correlation_id=%s detail=%s. The page is still served without this "
            "field (bounded blast radius, C6/R2.3).",
            tenant_id,
            error.dotted_key,
            error.correlation_id,
            error.detail,
        )
