"""Pure delivery helpers for :mod:`execute_and_deliver` (the helper half of the service).

Extracted VERBATIM from ``ExecuteAndDeliverService`` on 2026-12-09 (spec
``file-size-ceiling-guard``, task 4): the module had reached 802 lines, 2 over the hard 800-line
ceiling (``backend/scripts/check_file_length_ceiling.py``), and this block is a cohesive unit —
recipient/address resolution, CC normalization, operation validation, merge-value flattening and
the stable job-id derivation — that the orchestration methods simply CALL.

Why a MIXIN and not loose functions: every helper is invoked as ``self._x(...)`` / ``cls._x(...)``
from the service, and the helpers call each other the same way (``_validate_operation`` uses
``cls._resolve_operation`` / ``cls._find_named_row`` / ``cls._count_mailable``). A mixin keeps the
bodies BYTE-VERBATIM (no ``self.``/``cls.`` rewrites) and leaves every call site unchanged:
``ExecuteAndDeliverService(DeliveryHelpersMixin)`` resolves them through the MRO exactly as before.
Same shape as ``_membership_writes_fieldconfig_public.FieldConfigPublicMixin``.

Storage-agnostic by construction: ``_resolve_cc_default`` reads the injected sender resolver and
``_enrich_rows`` the optional tenant-config provider — both attributes the mixin sees only because
it is composed INTO that service class. Nothing here touches DynamoDB, SQS or SES.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

from sam.members.domain._delivery_models import (
    DEFAULT_RECIPIENT_FIELD,
    AdHocMailBody,
    AdHocMailInvalid,
)
from sam.members.domain.analytics_set import (
    DELIVERY_MODE_PER_RECIPIENT,
    DELIVERY_MODE_TO_FIXED,
)
from sam.members.domain.calculated_fields import build_calc_context, enrich_record

__all__ = ["DeliveryHelpersMixin"]


class DeliveryHelpersMixin:
    """The delivery-helper surface shared by :class:`ExecuteAndDeliverService`."""

    @staticmethod
    def _recipient_field(delivery: Mapping[str, Any]) -> str:
        """The dotted path that resolves a ``per_recipient`` address, defaulting to the member email.

        A delivery block MAY name an alternate contact column via ``recipient_field``; otherwise
        the canonical :data:`DEFAULT_RECIPIENT_FIELD` (``personal.email``) is used. The address
        is always resolved FROM the dataset row at run time — never stored on the block.
        """
        field_path = delivery.get("recipient_field")
        if isinstance(field_path, str) and field_path.strip():
            return field_path.strip()
        return DEFAULT_RECIPIENT_FIELD

    @staticmethod
    def _normalize_cc(value: Any) -> tuple[str, ...]:
        """Normalize a delivery's ``cc`` into a clean, de-duplicated address tuple (design D4/D5).

        Accepts the ``cc`` list a compose / template / tenant-default layer supplies: strips each
        entry, drops blanks + non-strings, and de-duplicates case-insensitively while preserving
        first-appearance order. Literal addresses AND ``{{…}}`` templates pass through unchanged —
        the WORKER renders any template with the job's merge values and de-dupes the result against
        To + enforces the recipient cap (design D6); this only cleans the list carried on the job.
        """
        if not isinstance(value, (list, tuple)):
            return ()
        out: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str):
                continue
            addr = item.strip()
            if not addr:
                continue
            key = addr.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(addr)
        return tuple(out)

    def _resolve_cc_default(self, tenant_id: str) -> tuple[str, ...]:
        """Resolve the tenant-authored CC default (R6) via the injected sender resolver.

        The LOWEST-precedence CC layer: a compose / template CC wins when supplied. Stamped as
        ``MailJob.cc_default`` so the worker can assemble ``compose or template or default``
        (design D5/D6). A resolver without the seam (or a unit fake) yields ``()``.
        """
        resolver = getattr(self._sender, "resolve_cc_default", None)
        if callable(resolver):
            return resolver(tenant_id)
        return ()

    # ── operation validation (R7, design D3) ──────────────────────────────────────────

    _TARGETS = ("one", "rows", "list")
    _MERGES = ("per_target", "single", "none")

    @classmethod
    def _resolve_operation(cls, body: AdHocMailBody) -> tuple[str, str]:
        """Resolve the effective (target, merge) for an ad-hoc body (design D1).

        Explicit knobs win; when absent, derive from the legacy ``mode`` (per_recipient →
        rows/per_target, to_fixed → list/none). Unknown explicit values pass through so
        :meth:`_validate_operation` rejects them with a clear 422 rather than silently ignoring.
        """
        target = body.target or None
        merge = body.merge or None
        if body.mode == DELIVERY_MODE_PER_RECIPIENT:
            target = target or "rows"
            merge = merge or "per_target"
        elif body.mode == DELIVERY_MODE_TO_FIXED:
            target = target or "list"
            merge = merge or "none"
        return target or "", merge or ""

    @classmethod
    def _validate_operation(cls, body: AdHocMailBody) -> None:
        """Refuse an invalid operation at enqueue (R7) — a clear 422, nothing enqueued (design D3).

        Rules: unknown knob value; ``target: rows`` + typed recipients (R7.4); ``target: one`` +
        ``merge: single`` needs a named row present (R7.2); an attachment cannot ride a per-row
        loop of >1 row (R7.3 — it would ship N copies); ``merge: none`` + a body that references
        ``{{…}}`` (R7.1 — would ship blanks). All raise :class:`AdHocMailInvalid`.
        """
        if body.target is not None and body.target not in cls._TARGETS:
            raise AdHocMailInvalid(
                f"unknown target {body.target!r} (expected one|rows|list)"
            )
        if body.merge is not None and body.merge not in cls._MERGES:
            raise AdHocMailInvalid(
                f"unknown merge {body.merge!r} (expected per_target|single|none)"
            )
        target, merge = cls._resolve_operation(body)

        typed = [r for r in body.recipients if isinstance(r, str) and r.strip()]
        if target == "rows" and typed:
            raise AdHocMailInvalid(
                "a 'rows' send addresses the result rows; pass a typed recipient list with "
                "target 'one'/'list', or drop it"
            )

        if target == "one" and merge == "single":
            if not body.result_rows:
                raise AdHocMailInvalid(
                    "target 'one' + merge 'single' needs a named row, but no result rows were sent"
                )
            if body.single_row_id and not cls._find_named_row(
                body.result_rows, body.single_row_id
            ):
                raise AdHocMailInvalid(
                    f"target 'one' + merge 'single': row {body.single_row_id!r} is not among the "
                    "sent result rows"
                )

        if (
            body.attachment is not None
            and target == "rows"
            and cls._count_mailable(body) > 1
        ):
            raise AdHocMailInvalid(
                "an attachment cannot ride a per-row loop of more than one row (it would ship "
                "one copy per member); a CSV/PDF export stays a single job"
            )

        if merge == "none":
            from sam.members.domain.template import merge_placeholders

            if merge_placeholders(body.subject) or merge_placeholders(body.body_html):
                raise AdHocMailInvalid(
                    "merge 'none' but the body references {{…}} placeholders; use a merge mode, "
                    "or remove the placeholders (an unresolved placeholder never ships)"
                )

    @staticmethod
    def _find_named_row(rows: Sequence[Mapping[str, Any]], row_id: str) -> bool:
        """True iff a sent result row is identified by ``row_id`` (member_id / id / record_id)."""
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            for key in ("member_id", "id", "record_id"):
                if row.get(key) == row_id:
                    return True
        return False

    @classmethod
    def _count_mailable(cls, body: AdHocMailBody) -> int:
        """Count result rows that resolve a recipient address (the per-row fan-out size)."""
        field_path = body.recipient_field or DEFAULT_RECIPIENT_FIELD
        return sum(
            1
            for row in body.result_rows
            if isinstance(row, Mapping) and cls._resolve_address(row, field_path)
        )

    @staticmethod
    def _resolve_address(row: Mapping[str, Any], field_path: str) -> str:
        """Resolve a recipient address from a result row by a dotted ``field_path``.

        Walks ``a.b.c`` into nested mappings (so ``personal.email`` reaches
        ``row["personal"]["email"]``), and also accepts the dotted key stored FLAT on the row
        (``row["personal.email"]``) since a pivot result row may already be flattened. Returns
        the stripped address string, or ``""`` when absent/blank/non-string (an unmailable row).
        """
        # Flat dotted key first (a flattened result row).
        flat = row.get(field_path)
        if isinstance(flat, str) and flat.strip():
            return flat.strip()

        # Otherwise walk the dotted path into nested mappings.
        current: Any = row
        for segment in field_path.split("."):
            if not isinstance(current, Mapping):
                return ""
            current = current.get(segment)
        return current.strip() if isinstance(current, str) and current.strip() else ""

    def _enrich_rows(
        self, tenant_id: str, rows: Sequence[Mapping[str, Any]]
    ) -> list[Mapping[str, Any]]:
        """Merge the CALCULATED fields into every row, once per run (spec 21 R3.5, DD-4).

        The repository hands back raw stored records, so a derived field (`scope_slug`) is absent
        until it is computed. This is the deliver path's half of the DD-4 rule "every read is
        enriched": it uses the SAME ``enrich_record`` helper as the membership reads, with a
        context built ONCE (one config read per run, cached in the reader), never per recipient.

        A service with no ``calc_context_provider`` returns the rows unchanged — the pre-spec-21
        envelope, byte for byte, which is what keeps every existing send test green.
        """
        if self._calc_context_provider is None:
            return list(rows)
        context = build_calc_context(self._calc_context_provider, tenant_id)
        return [enrich_record(row, context) for row in rows]

    @staticmethod
    def _flatten_merge_values(row: Mapping[str, Any]) -> dict[str, Any]:
        """Flatten a result row into a ``{merge_key: value}`` map for the mail-merge.

        The worker fills the template's ``{{ merge_field }}`` placeholders from this map. Both
        the top-level keys and the dotted paths into one level of nested mappings are exposed
        (so a template can reference either ``first_name`` or ``personal.email``), scalars only
        — nested mappings themselves are not injected as placeholder values. First-level only
        keeps the merge surface predictable (templates reference leaf fields).
        """
        merged: dict[str, Any] = {}
        for key, value in row.items():
            if isinstance(value, Mapping):
                for sub_key, sub_value in value.items():
                    if not isinstance(sub_value, Mapping):
                        merged[f"{key}.{sub_key}"] = sub_value
                        # Also expose the bare leaf key when it does not collide, so a template
                        # may reference `first_name` rather than `personal.first_name`.
                        merged.setdefault(str(sub_key), sub_value)
            else:
                merged[str(key)] = value
        return merged

    @staticmethod
    def _stable_job_id(
        tenant_id: str, set_id: str, run_id: str, mode: str, recipient: str
    ) -> str:
        """Derive the STABLE idempotency job id (design §4.2) from the run identity.

        Deterministic: the SAME ``(tenant_id, set_id, run_id, mode, recipient)`` always hashes
        to the SAME id, so an at-least-once SQS redelivery of a job carries the same id and the
        worker (task 4.3) dedupes it. Two distinct runs (different ``run_id``) — or two
        different recipients of one ``per_recipient`` run — never collide. A short SHA-256 hex
        digest keeps the id opaque, fixed-length, and safe as an SQS/DynamoDB key. The parts are
        length-prefixed before hashing so no two different tuples can alias by concatenation.
        """
        parts = (tenant_id, set_id, run_id, mode, recipient)
        payload = "\x00".join(f"{len(p)}:{p}" for p in parts)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]
