"""
Change-Op PATH helpers: the overlap guard and the truncation-bucket projections.

Extracted from :mod:`sam.members.repository.projection_config_write_repository`
(code-quality task 14) so the repository keeps only the writer itself. These are pure functions
over the stored row + a normalized op list — no DynamoDB, no boto3, no I/O — which is why they
can live beside (and be tested without) the repository.

They raise :class:`projection_change_op_contracts.ChangeOpError`, the same caller-safe rejection
the writer raises, which is why the contract module exists one layer below this one.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sam.members.repository.projection_change_op_contracts import (
    SET,
    ChangeOpError,
)

__all__ = [
    "bucket_entry_count",
    "project_bucket",
    "reject_overlapping_paths",
]


# ─────────────────────────────────────────────────────────────────────────────
# Module-level helpers (no boto3; pure logic)
# ─────────────────────────────────────────────────────────────────────────────


def reject_overlapping_paths(paths: list[tuple[str, ...]]) -> None:
    """Reject a Change-Op set whose paths overlap (design C2 multi-op semantics).

    Two paths OVERLAP when one is a prefix of (or identical to) the other, e.g.
    ``("overrides", "x")`` and ``("overrides", "x", "label")`` — DynamoDB would fail with
    "Two document paths overlap near …" on the expression, but we catch it first so the error
    is intelligible + BEFORE the call (caller-safe, no side effects).

    Raises :class:`ChangeOpError` naming BOTH paths so the caller can fix.
    """
    for i, a in enumerate(paths):
        for j, b in enumerate(paths):
            if i >= j:
                continue
            # a is a prefix of b (or vice versa) when slicing yields equality.
            shorter = min(len(a), len(b))
            if a[:shorter] == b[:shorter]:
                raise ChangeOpError(
                    f"document paths overlap: {list(a)} and {list(b)} — DynamoDB "
                    f"would reject this; split into separate calls"
                )


def bucket_entry_count(stored: Mapping[str, Any], parent_keys: tuple[str, ...]) -> int:
    """Count the entries a truncation bucket holds in the STORED row (task 8.4 / R11.5).

    A bucket is one or more stored parent maps (``functional_groups`` for the group catalog;
    ``fields`` + ``overrides`` for the field set). The count is the total number of keys across
    those maps. A missing / non-map parent contributes 0 (an unauthored row is empty, not an
    error — it can only grow, so it never trips the tripwire)."""
    total = 0
    for parent in parent_keys:
        value = stored.get(parent)
        if isinstance(value, Mapping):
            total += len(value)
    return total


def project_bucket(
    stored: Mapping[str, Any],
    parent_keys: tuple[str, ...],
    normalized: list[dict],
) -> tuple[int, int]:
    """Project a bucket's post-write entry count + count explicit whole-entry deletes (R11.5).

    Walks the normalized ops and applies ONLY those that change the ENTRY COUNT of a map in this
    bucket — i.e. ops whose path is exactly ``[parent, entry_key]`` (a WHOLE entry), for a parent in
    ``parent_keys``:
      * ``SET`` of a whole entry whose key is NOT already present → +1 (growth / create).
      * ``SET`` of a whole entry whose key IS already present → 0 (replace in place).
      * ``REMOVE`` of a whole entry that IS present → -1, AND counts as one explicit delete.
    Attribute-level ops (path length != 2, e.g. ``[parent, key, attr]``) never change the entry
    count and are ignored here. Ops targeting a different bucket's parents are ignored.

    Returns ``(projected_count, explicit_whole_entry_deletes)`` — the projected total entry count
    across the bucket's maps after the ops, and how many of the ops were whole-entry REMOVEs (the
    legitimate deletes the tripwire allows the count to drop by)."""
    # Per-parent entry-key sets, started from what is actually stored, then mutated by the ops so
    # the projected count reflects the post-write state. A WHOLE-PARENT op (path length 1) replaces
    # or removes the entire map — that is the classic silent-truncation vector (the "replace the
    # whole fields/functional_groups map with a partial payload" bug this spec exists to kill), so
    # it MUST be scored, not ignored.
    present: dict[str, set] = {}
    for parent in parent_keys:
        value = stored.get(parent)
        present[parent] = set(value.keys()) if isinstance(value, Mapping) else set()

    explicit_deletes = 0

    for op in normalized:
        path = op["path"]
        parent = path[0]
        if parent not in present:
            continue  # not this bucket

        if len(path) == 1:
            # WHOLE-PARENT op — replaces/removes the entire map (the truncation vector). The
            # Change-Op model should NEVER emit this (it addresses individual entries); if a logic
            # bug does, score it by the new value's entry count so a partial payload is caught.
            if op["action"] == SET:
                new_value = op["value"]
                present[parent] = (
                    set(new_value.keys()) if isinstance(new_value, Mapping) else set()
                )
            else:  # REMOVE of the whole parent map — zero entries left
                present[parent] = set()
            continue

        if len(path) != 2:
            continue  # attribute-level op (len >= 3) — does not change entry count

        entry_key = path[1]
        keys = present[parent]
        if op["action"] == SET:
            # Add a NEW entry (growth); a SET on an existing key replaces in place (no change).
            keys.add(entry_key)
        else:  # REMOVE of a whole entry — an explicit, legitimate delete
            keys.discard(entry_key)
            explicit_deletes += 1

    projected = sum(len(keys) for keys in present.values())
    return projected, explicit_deletes
