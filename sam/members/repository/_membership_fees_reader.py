"""``config#membership_fees`` reads for the Members projection config reader (spec 50 - memberships).

INTERNAL helper module of :mod:`sam.members.repository.projection_config_reader` (the same
cohesive-mixin split as ``_scope_reader`` / ``_fields_overlay_reader`` / ``_mail_config_reader``).
:class:`_MembershipFeesReadMixin` is composed into the public ``MembersProjectionReader``; it relies
on the shared read infrastructure from :class:`_config_reader_base._ConfigReaderBase`
(``_find_config_row``) resolved via the composed class' MRO. Nothing imports this module directly
except the reader facade.

The fee catalog is ONE small tenant-level ``config#membership_fees`` row (design §2; spec 50 -
memberships R2): ``{currency, rounding, fees{type_code -> {registration_fee, periods[]}}, version}``.
It is read whole (one row, cached per invocation like the sibling config rows) and is
*empty-is-valid* — a missing row resolves to ``{}`` (a tenant that has not authored fees yet), never
an error. This catalog is NOT the member record; the derived ``membership_fee`` calculated field
(spec R12) consumes this mapping.
"""

from __future__ import annotations

from collections.abc import Mapping

from sam.members.repository._config_reader_base import _CONFIG_ID_MEMBERSHIP_FEES


class _MembershipFeesReadMixin:
    """The ``config#membership_fees`` fee-catalog read (spec 50 - memberships, R2 / R12.11)."""

    def get_membership_fees(self, tenant_id: str) -> dict:
        """Return the tenant's fee catalog from the ``config#membership_fees`` row (spec R2).

        Resolved VIEW (steering 39 — no raw physical shape crosses the boundary): the stored
        ``config#membership_fees`` row is read, and this returns its DOMAIN slice::

            {"currency": str | None,
             "rounding": str | None,
             "fees": {type_code: {...}},
             "version": <catalog version | None>}

        ``currency`` / ``rounding`` are the catalog scalars (R2.2); ``fees`` is the per-type-money
        map keyed by the SAME type codes as the ``membership_type`` field options (R2.3);
        ``version`` is the row's concurrency version, exposed so a caller can make a cached copy
        version-aware (R12.11). Physical keys (``tenant_id`` / ``sk`` / ``entity_type``) are NOT
        returned.

        Empty-is-valid: a **missing** ``config#membership_fees`` row (the tenant has not authored
        fees yet) or a malformed ``fees`` attribute resolves to ``{}`` — the derived fee field then
        simply shows nothing for that tenant (R2.8), never an error. One ``Query`` per tenant
        partition via the shared per-invocation cache (same discipline as the sibling config
        readers).

        Args:
            tenant_id: The tenant (partition key) whose fee catalog to resolve.

        Returns:
            The resolved fee-catalog mapping (``{}`` when unauthored / missing).
        """
        row = self._find_config_row(tenant_id, _CONFIG_ID_MEMBERSHIP_FEES)
        if row is None:
            return {}
        fees = row.get("fees")
        return {
            "currency": row.get("currency"),
            "rounding": row.get("rounding"),
            "fees": dict(fees) if isinstance(fees, Mapping) else {},
            "version": row.get("version"),
        }
