"""Explicit ``config#views`` residue cleanup (the retired view_contexts row).

Extracted VERBATIM from :mod:`services.projection_sync` (code-quality-fixes-2026-12-01
task 11): a pure structural move, no behaviour change. ``config#views`` is no longer emitted,
but a row written before its retirement is ORPHANED (the reconcile only sweeps
``scopegrant#…``), so this explicit tenant-scoped cleanup deletes it. Kept as its own
mixin so the one-off retirement path is not read as part of the steady-state sync.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

from services import projection_schema as schema

logger = logging.getLogger(__name__)

__all__ = ["ProjectionConfigViewsCleanupMixin"]


class ProjectionConfigViewsCleanupMixin:
    """The ``config#views`` residue sweep of :class:`ProjectionSync` (mixin).

    Requires only ``self.table``. Dry-run by default; never touches MySQL and never leaves
    the caller's own tenant partitions."""

    def delete_config_views_residue(
        self, administrations: Sequence[str], *, dry_run: bool = True
    ) -> dict[str, int]:
        """Delete stored ``config#views`` PROJECTION residue per tenant (R2.1/R2.6).

        Phase 2 step (d): ``config#views`` (the retired Members ``view_contexts``
        column-layouts) is NO LONGER emitted — the builder was removed and the sync
        never produces the row (``config#views`` would even fail
        :func:`validate_items` now). BUT a stored row written BEFORE retirement is
        ORPHANED: unlike ``scopegrant#…`` rows (swept by
        :meth:`_reconcile_scopegrants`), ``config#*`` rows are UPSERT-ONLY — the
        reconcile is confined to the ``scopegrant#…`` SK space and never deletes a
        ``config#*`` row (see
        ``test_sync_reconcile_never_deletes_non_scopegrant_rows``). So an orphaned
        ``config#views`` row is never swept automatically; this explicit, tenant-scoped
        cleanup removes it.

        Tenant-scoped (Property 1/2, R5.4): each tenant's row is addressed by its own
        partition key (``build_key(administration, 'config#views')``) via ``get_item``
        — the loop never addresses another tenant's partition. Confined to the single
        ``config#views`` SK per tenant: no other record type is read or deleted.

        Idempotent (R2.1): a tenant with no residue contributes 0; a re-run after a
        successful apply finds nothing and deletes 0 — a safe no-op.

        ``dry_run`` is the DEFAULT: a dry run COUNTS the present residue rows and makes
        NO write; pass ``dry_run=False`` to actually ``delete_item`` them. Mirrors the
        ``--dry-run`` contract of the companion MySQL migration
        (``retire_members_view_contexts.py``) — but this touches the DynamoDB projection
        table, not MySQL, so it lives with the sole-writer of that table (here), not in
        a MySQL migration.

        Args:
            administrations: The tenant scopes to clean. No tenant name is hardcoded —
                the caller supplies the tenants from the data (`31` Data Ownership).
            dry_run: When True (default), only count; when False, delete.

        Returns:
            A summary dict ``{"scanned": <rows present>, "deleted": <rows deleted>}``.
            ``deleted`` is 0 on a dry run.
        """
        views_sk = schema.build_sort_key(
            schema.RECORD_TYPE_CONFIG, schema.CONFIG_ID_VIEWS
        )
        scanned = 0
        deleted = 0
        for administration in administrations:
            key = schema.build_key(administration, views_sk)
            response = self.table.get_item(Key=key)
            stored = response.get("Item") if isinstance(response, Mapping) else None
            if not stored:
                continue
            scanned += 1
            logger.info(
                "config#views residue present for tenant %r%s",
                administration,
                " (dry run — not deleting)" if dry_run else "",
            )
            if dry_run:
                continue
            self.table.delete_item(Key=key)
            deleted += 1
        logger.info(
            "config#views residue cleanup %s: %d scanned, %d deleted.",
            "DRY RUN" if dry_run else "APPLIED",
            scanned,
            deleted,
        )
        return {"scanned": scanned, "deleted": deleted}
