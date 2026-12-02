"""Ordered exception -> HTTP-response policy for the Members edge.

Extracted VERBATIM from :func:`sam.members.handler.app.handler` (code-quality-fixes-2026-12-01 task 6 — a pure structural refactor, no behaviour
change). The edge keeps its thin-adapter
shape (parse -> authenticate -> route -> delegate) and hands ONLY the failure shaping here, so
the mapping table can be read, reviewed, and unit-tested on its own instead of inside a
1036-line module.

THE ORDER IS THE CONTRACT. Each mapping exists because a specific caller (the SPA) must tell one
failure apart from another; a generalisation placed too early would swallow a case that has to
stay distinguishable. Most classes here subclass ``RuntimeError`` / ``ValueError`` /
``PermissionError``, and several are the BASE of a more specific fault (e.g.
``ConfigFieldsCrudError`` is the base of ``SlugAuthorRejected``), so the checks run
SPECIFIC -> GENERAL and the generic 500 fallback is LAST — exactly the order the ``except``
clauses had inline. Never re-order a branch without re-reading the note attached to it.

Two invariants carried over unchanged (steering 30/35/39):

- a DELIBERATE, caller-safe validation error keeps its own message (``str(exc)``);
- an UNANTICIPATED fault is logged SERVER-side with its traceback and answered with a generic
  message + stable code — ``str(exc)`` is never sent to the client (no internals/PII,
  CodeQL py/stack-trace-exposure).

The stale-SPA-bundle policy itself lives in :mod:`sam.members.handler.stale_bundle`; this module
only invokes it.
"""

from __future__ import annotations

import logging
from typing import Any

from sam.members.domain.ai_improve import AIConfigError, AIServiceError
from sam.members.domain.analytics_set import AnalyticsSetValidationError
from sam.members.domain.application_publish import (
    PublishNotReady,
    PublishPipelineNotWired,
    PublishSlugConflict,
    PublishSlugRejected,
)
from sam.members.domain.config_fields_crud_service import (
    SlugAuthorConflict,
    SlugAuthorRejected,
)
from sam.members.domain.execute_and_deliver import (
    AdHocMailInvalid,
    DeliveryNotConfigured,
    MailNotCertified,
)
from sam.members.domain.look_and_feel_settings_service import (
    CrossTenantCopyError,
    LookAndFeelValidationError,
)
from sam.members.domain.membership_service import (
    AnalyticsSetConflict,
    AnalyticsSetNotFound,
    MemberNotFound,
    MembershipTypeConflict,
    MembershipTypeNotFound,
    MemberValidationError,
    ScheduleNotFound,
    ScopeDenied,
)
from sam.members.domain.membership_type_catalog import MembershipTypeValidationError
from sam.members.domain.template import TemplateValidationError
from sam.members.domain.template_service import TemplateNotFound
from sam.members.handler._dispatch import (
    ConfigFieldsCrudError,
    ConfigWriteValidationError,
    CursorError,
    MailRunNotFound,
    RouteNotImplemented,
    StaleClientBundleError,
)
from sam.members.handler._http import _error, _field_errors_array
from sam.members.handler.routes import RouteSpec
from sam.members.handler.stale_bundle import stale_client_bundle_rejection
from sam.members.repository.projection_config_write_repository import StaleVersionError

logger = logging.getLogger(__name__)

__all__ = ["map_dispatch_error"]


def map_dispatch_error(
    exc: BaseException, *, spec: RouteSpec, request_id: str | None = None
) -> dict[str, Any]:
    """Shape a failure raised while dispatching ``spec`` into the edge's error envelope.

    Args:
        exc: The exception raised by the domain dispatch (service + repository).
        spec: The resolved :class:`RouteSpec` (feeds the ``route`` field and the logs).
        request_id: The API-Gateway request id (``context.aws_request_id``) for server-side logs.

    Returns:
        The API-Gateway proxy response dict. ``str(exc)`` is only ever surfaced for the
        DELIBERATE, caller-safe validation errors; everything else gets a stable code and a
        generic message. The generic 500 is the last resort.
    """
    if isinstance(exc, RouteNotImplemented):
        logger.info("Members route '%s' resolved but not implemented yet", spec.name)
        return _error(
            501, "Not implemented", code="errors.api.notImplemented", route=spec.name
        )
    if isinstance(exc, PublishNotReady):
        # The application-form publish (spec 12 Task 2.1, R5.4) was REFUSED by the readiness gate
        # BEFORE any write: a precondition (slug / certified sender / ≥1 on-form field) is missing,
        # so NO artifact was emitted. Unlike the NEUTRAL public 409 (ApplicationNotAvailable), this
        # is the verified Tenant_Admin publishing their OWN form — "show, don't silently block"
        # (spec 11 R6): the TYPED reason is surfaced so the frontend Publish button (task 6.2) can
        # explain exactly what to fix. Mapped to a 409 (the request is well-formed + authorized,
        # but the form is not in a publishable state — distinct from a 422 malformed body / a 404).
        return _error(
            409,
            "The application form is not ready to publish",
            code=exc.code,
            reason=exc.reason.value,
        )
    if isinstance(exc, PublishSlugRejected):
        # spec 14 Task 8.1: the tenant is ready and the artifact rendered, but the stored slug is
        # malformed/reserved or violates the SEC-4 prefix-ownership rule (it does not sit under the
        # tenant's own public prefix). NO marker was claimed and no write reached. Mapped to a 422
        # (a well-formed, authorized request whose slug value is invalid — distinct from the 409
        # readiness refusal and the 409 foreign-owned conflict) carrying the validator's own
        # caller-safe detail (no internals, steering 30/37).
        return _error(
            422,
            exc.detail,
            code=exc.code,
            route=spec.name,
        )
    if isinstance(exc, PublishSlugConflict):
        # spec 14 Task 8.1 (clobber backstop, R4.4): the slug is already claimed by a FOREIGN owner
        # (a different plane / kind / tenant), so the publish REFUSES to overwrite it and performs
        # no write. Mapped to a 409 (conflict with existing state) carrying a GENERIC, no-internals
        # message — never the raw SlugTaken / str(e). A same-owner re-publish is idempotent and
        # never reaches here.
        return _error(
            409,
            "That page address is already in use",
            code="errors.application.publishSlugConflict",
            route=spec.name,
        )
    if isinstance(exc, PublishPipelineNotWired):
        # The tenant PASSED the readiness gate but the live publish pipeline is task 2.2 — the
        # route + readiness gate are REAL (task 2.1) and only the live S3 render/write + CloudFront
        # invalidation is dormant (additionally gated on the owner-run hosting migration, task 0.1
        # / R6.4). Mapped to a caller-safe 501 (the route resolved + the tenant is ready, but the
        # behaviour is not built yet) — never a 500, never str(e). Task 2.2 removes this seam.
        logger.info(
            "Members application-form publish reached the ready seam but the live pipeline "
            "is not wired yet (task 2.2, migration-gated)"
        )
        return _error(
            501,
            "Publish pipeline not yet wired",
            code="errors.application.publishNotWired",
            route=spec.name,
        )
    if isinstance(exc, MemberNotFound):
        # Missing member within the tenant, OR out of the caller's scope on a READ —
        # deliberately indistinguishable so a scoped caller cannot probe for out-of-scope
        # records.
        return _error(404, "Not found", code="errors.api.notFound")
    if isinstance(exc, MembershipTypeNotFound):
        # Absent Lidmaatschap Beheer catalog entry for the tenant (design C8) → 404,
        # consistent with the member not-found mapping above (update/delete of an absent code).
        return _error(404, "Not found", code="errors.api.notFound")
    if isinstance(exc, MembershipTypeConflict):
        # Creating a catalog entry whose type_code already exists (design C8) → 409 Conflict;
        # never a silent overwrite of a live type (an intentional change uses the PUT route).
        return _error(
            409, "Membership type already exists", code="errors.membershiptype.conflict"
        )
    if isinstance(exc, MembershipTypeValidationError):
        # A malformed catalog write (blank/invalid code, missing nl label, non-int order) →
        # 422 Unprocessable, carrying the per-field errors as an RFC 9457 array (v1.0).
        return _error(
            422,
            "Validation failed",
            code="errors.validation.failed",
            errors=_field_errors_array(exc.errors),
        )
    if isinstance(exc, AnalyticsSetNotFound):
        # Absent analytics-set for the tenant (F-012) → 404, consistent with the member /
        # catalog not-found mappings (get/update/delete of an absent set_id).
        return _error(404, "Not found", code="errors.api.notFound")
    if isinstance(exc, ScheduleNotFound):
        # Absent schedule for the tenant (R5) → 404, consistent with the analytics-set /
        # member / catalog not-found mappings (get/update/delete of an absent schedule_id).
        return _error(404, "Not found", code="errors.api.notFound")
    if isinstance(exc, MailRunNotFound):
        # A send-run (R9.2) that is absent in the tenant, OR exists but was triggered by
        # ANOTHER user and the caller is not a Tenant_Admin (R9.3) → 404, deliberately
        # indistinguishable so a scoped caller cannot probe for another user's runs (mirrors
        # the member-read not-found policy).
        return _error(404, "Not found", code="errors.api.notFound")
    if isinstance(exc, AnalyticsSetConflict):
        # Creating an analytics-set whose set_id already exists (F-012) → 409 Conflict. With a
        # server-generated uuid4 this is effectively unreachable; carried for symmetry.
        return _error(
            409, "Analytics set already exists", code="errors.analyticsset.conflict"
        )
    if isinstance(exc, AnalyticsSetValidationError):
        # A malformed analytics-set write (blank name, bad kind, non-mapping definition) → 422
        # Unprocessable, carrying the per-field errors as an RFC 9457 array (v1.0).
        return _error(
            422,
            "Validation failed",
            code="errors.validation.failed",
            errors=_field_errors_array(exc.errors),
        )
    if isinstance(exc, DeliveryNotConfigured):
        # A `deliver` (R4, task 4.2) was requested for a set that has NO stored delivery block —
        # there is nothing to send. A caller error (not a not-found: the set exists), mapped to a
        # 422 so the SPA can tell "set has no delivery, configure one first" apart from a 404.
        return _error(
            422,
            "The analytics set has no delivery block configured",
            code="errors.analyticsset.delivery.notConfigured",
        )
    if isinstance(exc, AdHocMailInvalid):
        # The ad-hoc send body (POST /members/mail/send, mail-spec task 2.1) is malformed — an
        # unknown `mode`, a `to_fixed` with no recipients, or a `per_recipient` with no result
        # rows. There is no entity validate() behind an ad-hoc compose (unlike a saved set), so
        # the shared send service validates the body SHAPE and raises this; mapped to a 422 so
        # the SPA can tell "fix the compose" apart from a not-certified refusal (Property 6 —
        # never a silent enqueue-of-nothing). Carries the service's detail for the message.
        return _error(
            422,
            "The mail compose is invalid",
            code="errors.mail.adHocInvalid",
            detail=exc.detail,
        )
    if isinstance(exc, MailNotCertified):
        # The pre-send certification gate (mail-spec task 1.3, R4.2/R5.2) refused BEFORE enqueue:
        # the tenant's mail is not enabled / not certified / has no projected domain, so there is
        # no usable verified From — NOTHING was queued and NO substitute sender was used (the
        # jabaki.nl regression stays dead; Property 2/4/6). Mapped to a 422 carrying the TYPED
        # machine reason so the SPA renders the right bilingual message + action (R8.1/R8.6a)
        # rather than string-sniffing — "your tenant's mail is not certified — contact your
        # administrator".
        return _error(
            422,
            "The tenant mail sender is not certified",
            code="errors.mail.notCertified",
            reason=exc.reason.value,
        )
    if isinstance(exc, TemplateNotFound):
        # Absent stored mail template for the tenant (R2) → 404, consistent with the member /
        # catalog / analytics-set not-found mappings (get/update/delete of an absent template).
        return _error(404, "Not found", code="errors.api.notFound")
    if isinstance(exc, TemplateValidationError):
        # A malformed template write (blank name, no usable language, bad merge fields) → 422
        # Unprocessable, carrying the per-field errors as an RFC 9457 array (v1.0). Also covers
        # a render-time data fault (an absent language variant / missing body object) surfaced
        # by the service as a TemplateValidationError.
        return _error(
            422,
            "Validation failed",
            code="errors.validation.failed",
            errors=_field_errors_array(exc.errors),
        )
    if isinstance(exc, ScopeDenied):
        # A scoped caller attempted a WRITE outside their allowed_scopes (Property 4). Unlike a
        # read (404, no existence leak), an authenticated+entitled write out of scope is an
        # honest authorization denial.
        return _error(403, "Forbidden", code="errors.api.forbidden")
    if isinstance(exc, MemberValidationError):
        # A well-formed write that violates the fixed-field or tenant validate_member rules
        # (design C2/C5) → 422 Unprocessable, carrying the per-field errors as an RFC 9457 array.
        return _error(
            422,
            "Validation failed",
            code="errors.validation.failed",
            errors=_field_errors_array(exc.errors),
        )
    if isinstance(exc, ConfigWriteValidationError):
        # A DELIBERATE, caller-safe config-write validation error (spec 02, Task 1.6): a
        # `configId` outside the closed {fields, scope, mail} set (incl. `views`/unknown), or a
        # malformed per-`configId` body. The write path was NOT entered. Mapped to a 400 with the
        # explicit, caller-safe message (SAM-plane conventions, steering 35: a deliberate
        # validation error keeps its message — only the caught-exception path below echoes
        # nothing). This precedes the generic `except Exception` so a validation 400 is never
        # mis-shaped as a 500.
        return _error(
            400,
            str(exc),
            code="errors.validation.failed",
        )
    if isinstance(exc, SlugAuthorRejected):
        # bugfix-slug-lifecycle task 3.1: the authored application-form slug is malformed/reserved
        # or violates the SEC-4 prefix-ownership rule (it does not sit under the tenant's own
        # public prefix). NO marker was claimed and config#fields.slug was NOT persisted. Mapped to
        # a 422 (a well-formed, authorized request whose slug VALUE is invalid — distinct from
        # the 409 foreign-owner conflict and the generic 400 ops-validation) carrying the
        # validator's own caller-safe detail (no internals, steering 30/37). A
        # ConfigFieldsCrudError subclass, so this branch MUST precede the generic
        # `ConfigFieldsCrudError` 400 to be mapped as a 422.
        return _error(
            422,
            exc.detail,
            code="errors.validation.failed",
            route=spec.name,
        )
    if isinstance(exc, SlugAuthorConflict):
        # bugfix-slug-lifecycle task 3.1 (clobber backstop, R4.4): the authored slug is already
        # claimed by a FOREIGN owner (a different plane / kind / tenant), so the op REFUSES to
        # overwrite it and persists NOTHING. Mapped to a 409 (conflict with existing state)
        # carrying a GENERIC, no-internals message — never the raw SlugTaken / str(e). A
        # same-owner re-author is idempotent and never reaches here.
        return _error(
            409,
            "That page address is already in use",
            code="errors.application.slugConflict",
            route=spec.name,
        )
    if isinstance(exc, ConfigFieldsCrudError):
        # A DELIBERATE, caller-safe config#fields Change-Op validation error (spec 03 Task 2.7):
        # a malformed ops envelope (empty/absent ops list, an op that is not an object, an unknown
        # op token, a missing identity / attrs), or an out-of-surface attribute the disjoint op
        # surfaces reject (an `application_*` attr on `set_field`, a definition attr on
        # `set_field_application`). No write was committed (the service raises before `apply_ops`,
        # or `apply_ops` rejects atomically). Mapped to a 400 with the explicit, caller-safe
        # message (SAM-plane conventions, steering 35/39 — a deliberate validation error keeps
        # its message; it carries no raw internals). Precedes the generic `except Exception` so a
        # validation 400 is never mis-shaped as a 500.
        return _error(
            400,
            str(exc),
            code="errors.validation.failed",
        )
    if isinstance(exc, CrossTenantCopyError):
        # spec 15 Task 8.1 (Req 9.4): a Layer-1 look-and-feel COPY whose source page belongs to a
        # DIFFERENT tenant than the verified target. The service rejects it BEFORE any read or
        # write, so neither tenant's state is touched. Mapped to a caller-safe 403 ("not
        # permitted") with a GENERIC message — it must NOT confirm whether the other tenant/page
        # exists (no cross-tenant information leak, never str(e)). A PermissionError subclass,
        # DISTINCT from the LookAndFeelValidationError 422 below, so it is a 403 not a 422; placed
        # before the generic `except Exception` so it is never mis-shaped as a 500.
        return _error(
            403,
            "Forbidden",
            code="errors.api.forbidden",
            route=spec.name,
        )
    if isinstance(exc, LookAndFeelValidationError):
        # spec 15 Task 8.1 (Req 3.4 / Req 4.5): a DELIBERATE, caller-safe Layer-1 look-and-feel
        # rejection — an unsupported attribute, a value outside its permitted set, an unknown page
        # id, or a missing `attribute` on the author action. The service raises BEFORE any write,
        # so the Page's previously stored values are UNCHANGED by construction. Mapped to a 422
        # identifying the rejected setting (the message names only the client's own key/value —
        # safe to surface, no internals, steering 30/37, never str of an internal fault). A
        # ValueError subclass; placed before the generic `except Exception` so a deliberate
        # validation 422 is never mis-shaped as a 500.
        return _error(
            422,
            str(exc),
            code="errors.validation.failed",
            route=spec.name,
        )
    if isinstance(exc, StaleClientBundleError):
        # STALE-SPA-BUNDLE guard (spec 03 Task 5.3a — design "Migration/rollout Slice 3"): a
        # `PUT /members/config/fields` write arrived in the RETIRED whole-overlay shape (a whole
        # record keyed by `fields`/`overrides`/`fixed_overrides`/`functional_groups`/
        # `field_overlay`, no `ops` list) — i.e. a CACHED OLD SPA bundle that has not reloaded
        # since the Change-Op switch. NO write was attempted (the guard fires at the edge before
        # any op is derived). The status/code policy itself lives in
        # :mod:`sam.members.handler.stale_bundle` (so the "reload the app" contract has ONE home);
        # this branch only shapes the envelope. A RuntimeError subclass, so it MUST precede the
        # generic fallback to be caught as a 409, not a 500.
        status, message, code = stale_client_bundle_rejection(exc)
        return _error(status, message, code=code)
    if isinstance(exc, StaleVersionError):
        # The config#fields Change-Op version-conditional write was REJECTED because the row
        # changed under the caller (spec 03 design D5 / R6): the base version read no longer
        # matches, so the atomic `update_item` failed its ConditionExpression and NO partial
        # change was made. Mapped to a caller-safe 409 "reload and retry" with a stable code and
        # NO internals (steering 39). By the time this fires the service (task 4.1) has ALREADY
        # made its guarded one-shot auto-retry (re-read + re-derive + retry once for a shared-row
        # conflict from an UNRELATED edit) and the client_op_id idempotency path has been checked
        # in the repository — so a StaleVersionError reaching here is a genuine, repeated conflict
        # on the SAME identity. A RuntimeError subclass, so it must precede the generic fallback.
        return _error(
            409,
            "Config was changed by another edit — reload and retry",
            code="errors.api.conflict",
        )
    if isinstance(exc, (AIServiceError, AIConfigError)):
        # The AI provider (OpenRouter) is unavailable: an upstream HTTP error / unusable
        # response (AIServiceError) or a missing/blank API key (AIConfigError). That is an
        # UPSTREAM/dependency failure, not a bug in this service nor a caller fault, so it is a
        # caller-safe 502 with a GENERIC message + stable code. The full exception (with stack)
        # is logged SERVER-side only; str(exc) is NEVER sent to the client (it can carry upstream
        # status/detail — CodeQL py/stack-trace-exposure). Both are RuntimeError subclasses, so
        # this MUST precede the generic fallback.
        logger.exception(
            "AI provider unavailable for Members route '%s' (request_id=%s)",
            spec.name,
            request_id,
        )
        return _error(
            502,
            "AI service unavailable",
            code="errors.api.aiUnavailable",
            route=spec.name,
        )
    if isinstance(exc, CursorError):
        # A client-supplied paging cursor (Req 25) that is malformed, stale, or does not belong
        # to the active tenant (a tampered cursor that tries to resume in another tenant's
        # partition — Property 1). It is a BAD REQUEST, not a server fault, and never a silent
        # cross-tenant read: a caller-safe 400 with a stable code, no internals.
        return _error(400, "Invalid paging cursor", code="errors.api.badRequest")
    if isinstance(exc, KeyError):
        # A resolved route missing an expected path param (defensive — the router only
        # matches when the {param} segments are present).
        return _error(
            400,
            "Bad request",
            code="errors.api.badRequest",
            missing=str(exc.args[0]) if exc.args else None,
        )
    # Any UNANTICIPATED error (a bug, a bad data shape, a dependency failure) becomes a BODIED
    # 500 — never an empty 502 the SPA can only render as "Failed to fetch". The full traceback
    # is logged SERVER-side (CloudWatch); the client gets only a stable code + generic message, no
    # internals/PII. This is the LAST resort — it must never be hoisted above an anticipated
    # domain mapping (mirrors the old trailing `except Exception`).
    logger.exception(
        "Unhandled error dispatching Members route '%s' (request_id=%s)",
        spec.name,
        request_id,
    )
    return _error(500, "Internal error", code="errors.api.serverError")
