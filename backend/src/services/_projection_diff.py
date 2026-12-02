"""The projection WRITE-DECISION diff helpers: version supersede + semantic content key.

Extracted VERBATIM from :mod:`services.projection_sync` (code-quality-fixes-2026-12-01
task 11): a pure structural move, no behaviour change. These two predicates ARE the write
decision (R1.2/R1.3 semantic content, R5.6 monotonic version) that
:meth:`ProjectionSync._conditional_put` applies. They are pure functions over a DynamoDB
item mapping — no table, no reader, no I/O — so they can be read and unit-tested on their
own instead of inside a 900-line orchestrator.

Re-exported by ``services.projection_sync`` (``_supersedes`` is part of its documented
surface).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from services import projection_schema as schema

__all__ = [
    "_CONTENT_EXCLUDED_ATTRS",
    "_content_key",
    "_supersedes",
]


def _supersedes(incoming_version: Any, stored_version: Any) -> bool:
    """Return True iff ``incoming_version`` should overwrite ``stored_version``.

    Monotonic rule (R5.6): write only when there is no stored version, or the
    incoming version is **strictly greater** than the stored one. Equal or lower
    versions are a no-op (idempotent, ordering-tolerant re-delivery). Comparison
    is delegated to the values' natural ordering; incomparable types raise, which
    is preferable to silently mis-ordering versions.
    """
    if stored_version is None:
        return True
    return incoming_version > stored_version


# Bookkeeping attribute names EXCLUDED from the content comparison (R1.5,
# design.md A3 step 2). ``version``/``updated_at`` are volatile recording/ordering
# metadata, NOT semantic payload: a row whose semantic content is unchanged but
# whose version advanced must NOT count as a "content change". The key attributes
# (``tenant_id``/``sk``) are the item's identity, not payload, so they are excluded
# too — the content key is computed per-key, so including them would be redundant
# and would wrongly make two different keys' contents never compare equal.
_CONTENT_EXCLUDED_ATTRS = frozenset(
    {
        schema.PARTITION_KEY_ATTR,
        schema.SORT_KEY_ATTR,
        schema.VERSION_ATTR,
        "updated_at",
    }
)


def _content_key(dynamo_item: Mapping[str, Any]) -> str:
    """Return a canonical, stable content key for a (stored or incoming) item.

    The WRITE DECISION is content-driven (R1.2/R1.3, design.md A3): two items are
    "the same content" iff their SEMANTIC PAYLOAD is equal, independent of the
    volatile ``version``/``updated_at`` bookkeeping (:data:`_CONTENT_EXCLUDED_ATTRS`)
    and of the key attributes (identity, compared separately per-key). The payload
    is canonicalised to a stable JSON string — ``sort_keys=True`` so attribute order
    never matters, ``default=str`` so a ``Decimal`` / ``datetime`` left on a stored
    row (DynamoDB numerics deserialize to ``Decimal``) renders deterministically.
    ``ensure_ascii=False`` keeps unicode payloads (e.g. ``Overleden``) stable rather
    than escaped.

    General (R1.7): computed over the FLAT ``to_dynamodb_item()`` shape, so it
    applies uniformly to ``config#fields`` / ``config#scope`` / ``config#mail`` and
    every base/scopegrant row — not a status/``config#fields`` special case.

    Args:
        dynamo_item: A rendered DynamoDB item dict (incoming
            :meth:`ProjectionItem.to_dynamodb_item` output, or a stored row read
            back via ``get_item``).

    Returns:
        A canonical JSON string of the item's semantic payload (excluding
        bookkeeping + key attrs). Equal strings ⇒ equal content ⇒ skip; different
        strings ⇒ content differs ⇒ write.
    """
    payload = {
        key: value
        for key, value in dynamo_item.items()
        if key not in _CONTENT_EXCLUDED_ATTRS
    }
    return json.dumps(
        payload, sort_keys=True, default=str, ensure_ascii=False, separators=(",", ":")
    )


# NOTE (TASK 3.2, design.md A3 option (a)): the projection write carries NO
# DynamoDB ``ConditionExpression``. The single-process Flask monolith drains its
# projection queue SERIALLY (``projection_sync_trigger``), so there is no concurrent
# second writer of a given key to guard against; the write decision is content-driven
# (``_conditional_put``) and a datastore compare-and-set would only risk re-wedging a
# row (an equal/lower incoming version blocking a real content change). The former
# ``attribute_not_exists(#v) OR #v < :incoming`` guard was therefore removed.

# The parameter namespace carrying the Members tenant-scope config the C2 builders
# read. Mirrors ``_projection_config_builders._MEMBERS_PARAM_NAMESPACE`` (kept local
# so the facade does not import a private name): used to evict this tenant's cached
# members config before a build so the sync reads a non-stale source (R1.1, A2).
