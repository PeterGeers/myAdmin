"""Delete-reconcile mixin: sweep projection rows whose source item disappeared.

Extracted VERBATIM from :mod:`services.projection_sync` (code-quality-fixes-2026-12-01
task 11): a pure structural move, no behaviour change.

The reconcile is the ONLY deleting side of the sync, and it is deliberately confined to the
``scopegrant#…`` sort-key space (``config#*`` rows are upsert-only — see
:meth:`delete_config_views_residue`). It runs as a MIXIN so ``ProjectionSync`` keeps one
instance identity, its ``self.table`` / ``self.reader`` seams and its sole-writer guarantee:
the methods are unchanged, only their file moved.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from services import projection_schema as schema
from services.projection_builder import ProjectionItem

__all__ = ["ProjectionReconcileMixin"]


class ProjectionReconcileMixin:
    """The ``scopegrant#…`` delete-reconcile half of :class:`ProjectionSync` (mixin).

    Requires only what ``ProjectionSync`` already provides: ``self.table`` (the projection
    table wrapper) and the tenant-scoped partition key. Nothing here writes MySQL, emits a
    ``config#*`` row, or addresses another tenant's partition.
    """

    def _reconcile_scopegrants(
        self, administration: str, desired_items: Sequence[ProjectionItem]
    ) -> int:
        """Delete obsolete ``scopegrant#…`` rows for one tenant (ODx4b, task 3.5).

        Computes the DESIRED set of ``scopegrant#<email>#<dimension>`` sort keys
        (from :func:`build_scopegrant_rows` over the tenant's ``user_tenant_scope``)
        and deletes every STORED ``scopegrant#…`` row whose sort key is NOT in that
        set. This is what makes REMOVALS and DOWNGRADES propagate — a version bump
        alone can only supersede a present row, never delete an orphaned one.

        Tenant-scoped (Property 1/2): the stored rows are read with a ``query`` on
        this tenant's partition (``tenant_id = administration``) filtered to
        ``begins_with(sk, 'scopegrant#')``, so the reconcile never addresses — let
        alone deletes — another tenant's partition. Confined to the ``scopegrant#…``
        SK space: non-scopegrant rows (``tenant``/``module#*``/``role#*``/
        ``config#*``) are never listed and never deleted (they have their own
        lifecycle, out of s5d's scope).

        Idempotent: on an unchanged re-sync the stored set equals the desired set,
        so nothing is deleted; deleting an already-absent row would be a harmless
        no-op regardless.

        Args:
            administration: The tenant scope (partition key) to reconcile.
            desired_items: The DESIRED scopegrant items just built for this tenant.

        Returns:
            The count of obsolete ``scopegrant#…`` rows deleted.
        """
        desired_sks = {item.sort_key for item in desired_items}
        deleted = 0
        for stored_sk in self._list_scopegrant_sort_keys(administration):
            if stored_sk in desired_sks:
                continue
            self.table.delete_item(Key=schema.build_key(administration, stored_sk))
            deleted += 1
        return deleted

    def _list_scopegrant_sort_keys(self, administration: str) -> list[str]:
        """Return the stored ``scopegrant#…`` sort keys for one tenant.

        Queries only THIS tenant's partition (``tenant_id = administration``) with
        a ``begins_with(sk, 'scopegrant#')`` key condition, so the read is
        tenant-scoped (Property 1/2) and confined to the ``scopegrant#…`` SK space
        (no other record type is listed). Paginates via ``LastEvaluatedKey`` so a
        tenant with many grants is fully reconciled.

        Args:
            administration: The tenant scope (partition key) to list.

        Returns:
            The stored ``scopegrant#…`` sort-key values (possibly empty).
        """
        scopegrant_prefix = schema.RECORD_TYPE_SCOPEGRANT + schema.SORT_KEY_SEPARATOR
        query_kwargs: dict[str, Any] = {
            "KeyConditionExpression": ("#pk = :pk AND begins_with(#sk, :sk_prefix)"),
            "ExpressionAttributeNames": {
                "#pk": schema.PARTITION_KEY_ATTR,
                "#sk": schema.SORT_KEY_ATTR,
            },
            "ExpressionAttributeValues": {
                ":pk": administration,
                ":sk_prefix": scopegrant_prefix,
            },
        }
        sort_keys: list[str] = []
        while True:
            response = self.table.query(**query_kwargs)
            if not isinstance(response, Mapping):
                break
            for row in response.get("Items", ()) or ():
                if not isinstance(row, Mapping):
                    continue
                sort_key = row.get(schema.SORT_KEY_ATTR)
                if isinstance(sort_key, str) and sort_key.startswith(scopegrant_prefix):
                    sort_keys.append(sort_key)
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            query_kwargs["ExclusiveStartKey"] = last_key
        return sort_keys

    def _reconcile_role_grants(
        self, administration: str, desired_items: Sequence[ProjectionItem]
    ) -> int:
        """Delete obsolete ``role#<email>#<role>`` rows for one tenant (Deliverable #2).

        Computes the DESIRED set of ``role#<email>#<role>`` sort keys (from the
        projection items built over the tenant's ``user_tenant_roles``) and deletes
        every STORED ``role#…`` row whose sort key is NOT in that set. This is what
        makes ROLE REMOVALS propagate — a version bump alone can only supersede a
        present row, never delete an orphaned one.

        Tenant-scoped (Property 1/2): the stored rows are read with a ``query`` on
        this tenant's partition (``tenant_id = administration``) filtered to
        ``begins_with(sk, 'role#')``, so the reconcile never addresses — let
        alone deletes — another tenant's partition. Confined to the ``role#…`` SK
        space: non-role rows (``tenant``/``module#*``/``config#*``/``scopegrant#…``)
        are never listed and never deleted (they have their own lifecycle).

        Idempotent: on an unchanged re-sync the stored set equals the desired set,
        so nothing is deleted; deleting an already-absent row would be a harmless
        no-op regardless.

        Args:
            administration: The tenant scope (partition key) to reconcile.
            desired_items: The DESIRED role items just built for this tenant.

        Returns:
            The count of obsolete ``role#…`` rows deleted.
        """
        desired_sks = {item.sort_key for item in desired_items}
        deleted = 0
        for stored_sk in self._list_role_sort_keys(administration):
            if stored_sk in desired_sks:
                continue
            self.table.delete_item(Key=schema.build_key(administration, stored_sk))
            deleted += 1
        return deleted

    def _list_role_sort_keys(self, administration: str) -> list[str]:
        """Return the stored ``role#…`` sort keys for one tenant.

        Queries only THIS tenant's partition (``tenant_id = administration``) with
        a ``begins_with(sk, 'role#')`` key condition, so the read is tenant-scoped
        (Property 1/2) and confined to the ``role#…`` SK space (no other record type
        is listed). Paginates via ``LastEvaluatedKey`` so a tenant with many roles is
        fully reconciled.

        Args:
            administration: The tenant scope (partition key) to list.

        Returns:
            The stored ``role#…`` sort-key values (possibly empty).
        """
        role_prefix = schema.RECORD_TYPE_ROLE + schema.SORT_KEY_SEPARATOR
        query_kwargs: dict[str, Any] = {
            "KeyConditionExpression": ("#pk = :pk AND begins_with(#sk, :sk_prefix)"),
            "ExpressionAttributeNames": {
                "#pk": schema.PARTITION_KEY_ATTR,
                "#sk": schema.SORT_KEY_ATTR,
            },
            "ExpressionAttributeValues": {
                ":pk": administration,
                ":sk_prefix": role_prefix,
            },
        }
        sort_keys: list[str] = []
        while True:
            response = self.table.query(**query_kwargs)
            if not isinstance(response, Mapping):
                break
            for row in response.get("Items", ()) or ():
                if not isinstance(row, Mapping):
                    continue
                sort_key = row.get(schema.SORT_KEY_ATTR)
                if isinstance(sort_key, str) and sort_key.startswith(role_prefix):
                    sort_keys.append(sort_key)
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            query_kwargs["ExclusiveStartKey"] = last_key
        return sort_keys
