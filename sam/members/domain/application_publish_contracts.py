"""
Members application-publish — the pipeline's PORTS and ERRORS.

The publish service depends only on small seams (a slug reader, the readiness provider, the
public field-config read, the artifact writer, the publish-state writer), never on
boto3/HTTP/DynamoDB, and it reports refusal with a small, typed exception hierarchy
(design §C1 / RM-11). Both belong to the pipeline CONTRACT rather than to its orchestration,
so they live here; ``application_publish.py`` re-exports every name, keeping its ``__all__``
(the surface the handler, the dispatch wiring and the test harness import) unchanged.

Storage- and tenant-agnostic (steering 35): Protocols plus exception classes only — no I/O,
no boto3, no tenant branches.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from sam.members.repository.slug_marker_store import SlugMarker

__all__ = [
    "FormSlugReader",
    "LookAndFeelSettingsReader",
    "PublicFieldConfigReader",
    "PublicPageArtifactWriter",
    "PublicPrefixReader",
    "PublishNotReady",
    "PublishNotReadyReason",
    "PublishPipelineNotWired",
    "PublishSlugConflict",
    "PublishSlugRejected",
    "PublishStateWriter",
    "SlugMarkerClaimer",
]


@runtime_checkable
class FormSlugReader(Protocol):
    """Read the tenant's stored application-form ``slug`` from ``config#fields`` (forward read).

    Mirrors the Phase-1 forward reader
    :meth:`sam.members.repository.projection_config_reader.MembersProjectionReader.get_form_slug`
    (design C3): tenant → slug via the normal ``tenant_id``-pinned read. Fail-safe: a tenant with
    no stored slug resolves to ``None`` (the form has no public address yet). The service depends
    on this Protocol, never on where the row lives; the SAM-plane concrete is the projection
    reader (it satisfies this by duck-typing), tests pass a static one.
    """

    def get_form_slug(self, tenant_id: str) -> str | None:
        """Return the tenant's application-form ``slug``, or ``None`` when absent/unusable."""
        ...


@runtime_checkable
class PublicPrefixReader(Protocol):
    """Resolve the AUTHENTICATED tenant's public prefix for the SEC-4 prefix-ownership check.

    Mirrors
    :meth:`sam.members.repository.projection_config_reader.MembersProjectionReader.get_public_prefix`
    (Task 6.3): tenant → its single short ``public_prefix`` read off its OWN projected ``tenant``
    row (SAM reads its own projection, never calls Flask — ADR 0005). Empty-is-valid: a tenant with
    no projected prefix resolves to ``None`` (the prefix rule then refuses a NEW claim, but a
    grandfathered same-owner re-publish is still allowed). The service depends on this Protocol;
    the SAM-plane concrete is the projection reader (duck-typed), tests pass a static one.
    """

    def get_public_prefix(self, tenant_id: str) -> str | None:
        """Return the tenant's ``public_prefix``, or ``None`` when absent/unusable."""
        ...


@runtime_checkable
class SlugMarkerClaimer(Protocol):
    """Claim / resolve the shared ``_slugs/{slug}`` marker — Task 1's cross-plane slug store.

    The one shared surface (:class:`sam.members.repository.slug_marker_store.S3SlugMarkerStore`)
    that lets the application-form producer atomically claim its slug across planes WITHOUT a
    shared DB (design §C1 / D-SLUG). The service depends only on these two methods:

    - :meth:`claim` writes the structured marker BODY under an ``If-None-Match: *`` precondition;
      it is IDEMPOTENT for a same-owner re-publish (a body matching ``owner_plane`` + ``kind`` +
      ``tenant_id`` succeeds silently) and raises :class:`SlugTaken` for a FOREIGN owner (the
      clobber backstop) — ownership decided from the BODY, never the slug string (Property 2);
    - :meth:`resolve` returns the existing :class:`SlugMarker` (or ``None``), used ONLY to decide
      whether this is the tenant's OWN already-live slug (a grandfathered re-publish that must not
      be blocked by the prefix rule).

    The store's S3 client is injectable + lazy, so tests pass an in-memory fake and no AWS is
    touched (the LIVE write this service performs around the claim stays DORMANT — Task 9).
    """

    def claim(self, slug: str, owner: SlugMarker) -> None:
        """Atomically claim ``_slugs/{slug}`` for ``owner`` (idempotent / clobber backstop)."""
        ...

    def resolve(self, slug: str) -> SlugMarker | None:
        """Return the existing marker for ``_slugs/{slug}``, or ``None`` (fail-safe)."""
        ...


@runtime_checkable
class PublicPageArtifactWriter(Protocol):
    """Write the SERVED ``{slug}/`` artifacts + best-effort invalidate — spec 14 Task 9.1.

    The LIVE-write seam the publish flow lifts the dormant write onto (design §C4 / R5.1/R5.5).
    Distinct from :class:`SlugMarkerClaimer`: the claimer writes the ``_slugs/{slug}``
    control-plane marker; THIS writer writes the SERVED content under the ``{slug}/`` prefix
    (``index.html`` + ``form.json``) that CloudFront maps ``{slug}.jabaki.nl`` to, then performs a
    BEST-EFFORT CloudFront invalidation.

    The service depends only on this Protocol — no boto3 in the domain (steering 35/39). The
    SAM-plane concrete is
    :class:`sam.members.repository.public_page_artifact_store.S3PublicPageArtifactStore` (lazy +
    injectable S3/CloudFront clients); tests pass an in-memory fake, so no real AWS is touched.

    The ``put_object`` writes are the AUTHORITATIVE publish; the invalidation inside this call is
    best-effort / NON-FATAL (the known-deferred permission/ARN gap — Task 9.2). The writer must
    therefore SUCCEED (return normally) even when the invalidation cannot fire, so the publish is
    never failed by a cache-freshness optimisation.
    """

    def publish_artifacts(
        self, slug: str, *, index_html: str, form_json: bytes
    ) -> None:
        """Write ``{slug}/index.html`` + ``{slug}/form.json`` then best-effort invalidate."""
        ...


@runtime_checkable
class PublishStateWriter(Protocol):
    """Persist the publish-state metadata onto the tenant's ``config#fields`` row.

    Production: a thin adapter over :meth:`ConfigFieldsCrudService.set_publish_state` (a single
    version-conditional Change-Op that SETs ONLY ``published_version`` / ``published_at``). OPTIONAL
    on :class:`ApplicationPublishService` — absent, publish behaves exactly as before.
    """

    def record_publish(
        self, tenant_id: str, *, published_version: int, published_at: str
    ) -> None:
        """Persist ``published_version`` / ``published_at`` (raises on a failed write)."""
        ...


@runtime_checkable
class PublicFieldConfigReader(Protocol):
    """Resolve the PUBLIC, applicant-facing field schema for a tenant (the on-form field set).

    The SAME single filtering authority the submit edge uses
    (:meth:`MembershipService.get_public_field_config`, reused via
    :class:`sam.members.domain.application_service.ApplicationService` or the service directly):
    it returns the filtered schema whose ``fields`` list contains ONLY the fields the tenant
    marked ``application_visible``. The publish readiness gate counts that list to enforce the
    "≥1 on-form field" precondition — reusing the one filter, never re-deriving it (R5.2, no
    drift). The service depends on this Protocol; tests pass a static one.
    """

    def get_public_field_config(self, tenant_id: str) -> Mapping[str, Any]:
        """Return the filtered public schema; ``fields`` is the ordered on-form field list."""
        ...


@runtime_checkable
class LookAndFeelSettingsReader(Protocol):
    """Resolve the tenant's SAM-owned application-form presentation VALUES — spec 15 §C4 (Req 5.1).

    The Layer-3 wiring seam that feeds the stored ``Look_And_Feel_Settings`` into the Layer-2 CSS
    generator (``render_page_styles``) at publish time, closing the Req 5 defect where changing a
    look-and-feel setting had no observable effect on the published form. Mirrors the existing
    reader seams in this module (:class:`FormSlugReader` / :class:`PublicPrefixReader` /
    :class:`PublicFieldConfigReader`): tenant → resolved VALUES via the normal ``tenant_id``-pinned
    resolved-view read.

    Returns the resolved presentation VALUES only (the ``look_and_feel`` slice on ``config#fields``
    — DD-2), never generated CSS and never a Flask ``landing_page`` value (Req 2.1): CSS is Layer 2's
    job, and the capability reads exclusively SAM-owned state. Fail-safe / absent-is-valid: a tenant
    with no stored slice (or a missing key within it) resolves to an EMPTY mapping, which Layer 2
    turns into its SAM-owned defaults (Req 3.3 / 4.4 / 5.4) — an absent slice is never an error.

    The service depends on this Protocol, never on where the values live; the SAM-plane concrete is
    the projection reader's resolved-view read (it satisfies this by duck-typing), tests pass a
    static one.
    """

    def get_look_and_feel(self, tenant_id: str) -> Mapping[str, Any]:
        """Return the tenant's resolved presentation VALUES, or ``{}`` when absent (defaults)."""
        ...


class PublishNotReadyReason(str, Enum):
    """The TYPED, admin-facing reason a publish was refused (R5.4 "show, don't block").

    Unlike the neutral public 409, the admin publishing their OWN form is told WHICH precondition
    failed so they can fix it (slug / certified sender / on-form field). The edge renders the
    reason into a caller-safe envelope; the frontend Publish button (task 6.2) maps it to the
    right bilingual "why is Publish disabled" hint.
    """

    #: No stored form slug on ``config#fields`` — the admin has not authored a public address yet.
    NO_SLUG = "no_slug"
    #: No usable certified sender (``mail_certified`` + a projected ``mail_domain``).
    NO_CERTIFIED_SENDER = "no_certified_sender"
    #: No field is on the form (no resolved field has ``application_visible`` true).
    NO_ON_FORM_FIELD = "no_on_form_field"


class PublishNotReady(Exception):
    """A publish was REFUSED because the form is not ready to go live (R5.4 / D15 / spec 11 R6).

    Raised by :meth:`ApplicationPublishService.publish` BEFORE any write when a precondition
    (slug / certified sender / ≥1 on-form field) is missing — so NO partial/broken artifact is
    ever emitted. Carries the TYPED :class:`PublishNotReadyReason` (admin-facing: this surface is
    the verified Tenant_Admin publishing their OWN form, not the probeable public edge) so the
    edge can shape a clear envelope and the frontend can explain exactly what to fix.

    The edge maps this to a readiness-refusal status (409 — the request is well-formed and
    authorized, but the resource is not in a publishable state), matching the SAM error-envelope
    convention (steering 37). Deliberately distinct from a 422 validation error (a malformed
    body) and a 404 (unknown route/resource): a 409 "conflict with the current state" is the
    honest shape for "you cannot publish yet".
    """

    #: The stable machine/i18n code the edge renders (admin-facing readiness refusal).
    code: str = "errors.application.publishNotReady"

    def __init__(self, reason: PublishNotReadyReason, message: str | None = None):
        self.reason = reason
        super().__init__(
            message or f"application form not ready to publish: {reason.value}"
        )


class PublishSlugRejected(Exception):
    """A publish was REFUSED because the slug is malformed/reserved or violates the prefix rule.

    Raised by :meth:`ApplicationPublishService.publish` BEFORE the atomic claim when the stored
    slug fails the shared format/reserved contract
    (:func:`sam.members.domain.form_slug.validate_slug_format`) or the SEC-4 prefix-ownership rule
    (:func:`sam.members.domain.form_slug.validate_slug_prefix_ownership`) — so no marker is claimed
    and no artifact is written for an unownable slug. Carries a caller-safe ``detail`` (the
    validator's own no-internals message) the admin-facing edge surfaces on a 422 validation
    envelope (steering 30/37): the slug on config#fields is malformed or sits outside the tenant's
    own prefix namespace, which the admin must fix. Deliberately distinct from
    :class:`PublishNotReady` (a readiness gap) and :class:`PublishSlugConflict` (a foreign owner).
    """

    #: The stable machine/i18n code the edge renders for a rejected slug.
    code: str = "errors.application.publishSlugRejected"

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


class PublishSlugConflict(Exception):
    """A publish was REFUSED because the slug is already claimed by a FOREIGN owner (clobber backstop).

    Raised by :meth:`ApplicationPublishService.publish` when the atomic
    :meth:`SlugMarkerClaimer.claim` reports the ``_slugs/{slug}`` marker is owned by a DIFFERENT
    owner (a different plane / kind / tenant — :class:`SlugTaken`). The service NEVER overwrites a
    foreign marker (the clobber backstop, R4.4): it surfaces a caller-safe conflict and performs no
    write. The edge maps this to a 409 ("the slug is taken by someone else") carrying a generic,
    no-internals message — never the raw :class:`SlugTaken` / ``str(e)``. A same-owner re-publish
    never reaches this path (``claim`` is idempotent for a matching body).
    """

    #: The stable machine/i18n code the edge renders for a foreign-owned slug.
    code: str = "errors.application.publishSlugConflict"

    def __init__(self, slug: str):
        self.slug = slug
        super().__init__(f"slug '{slug}' is already claimed by another page")


class PublishPipelineNotWired(NotImplementedError):
    """The live render/write/invalidation pipeline is not wired yet — task 2.2 (dormant seam).

    Raised by the publish seam once a tenant has PASSED the readiness gate AND the artifact has
    been RENDERED (spec 14 Task 2.2 — the render step is now wired). The route, the readiness
    gate, and the shared-shell render are REAL and tested; the ONLY dormant part is the LIVE S3
    ``{slug}/index.html`` + ``form.json`` write and the CloudFront invalidation (R5.1/R5.2/R5.5),
    which is spec 14 Task 8 (claim + dry-run) / Task 9 (live), additionally gated on the owner-run
    hosting migration (task 0.1, R6.4). Those tasks replace the seam with the live write + flip the
    READY test to assert the written artifact. The edge maps this to a 501 (the publish route
    resolved, the tenant is ready, and the artifact is rendered, but the live write is not wired
    yet) carrying a caller-safe "publish pipeline not yet wired (migration-gated)" message — never
    a 500, never ``str(e)``.
    """

    #: The stable machine/i18n code the edge renders for the dormant seam.
    code: str = "errors.application.publishNotWired"

    def __init__(self, slug: str):
        self.slug = slug
        super().__init__(
            "application-form publish pipeline not yet wired (migration-gated, task 2.2)"
        )
