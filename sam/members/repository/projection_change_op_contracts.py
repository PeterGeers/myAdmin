"""
The Change-Op CONTRACT: the two write verbs and the caller-safe error types.

Extracted from :mod:`sam.members.repository.projection_config_write_repository`
(code-quality task 14). The op verbs (``SET`` / ``REMOVE``) and the three error types are the
vocabulary SHARED by the writer, its path helpers, the change-op dispatch layer, the migration
scripts and ~15 test modules — none of which may import the repository just to name an error.
Keeping them in one leaf module makes that dependency acyclic.

Pure declarations: three exception classes plus two string constants, no I/O, no boto3.
The repository re-exports every name here, so ``from ...projection_config_write_repository
import StaleVersionError, SET, REMOVE`` keeps working unchanged.
"""

from __future__ import annotations

__all__ = [
    "REMOVE",
    "SET",
    "ChangeOpError",
    "StaleVersionError",
    "TruncationTripwireError",
]


#: The two op actions the Change-Op path supports. A ``SET`` writes a value at a path; a
#: ``REMOVE`` deletes the attribute at a path. These are the ONLY two verbs — there is no
#: whole-record replace on the Change-Op path (R1.5).
SET = "SET"
REMOVE = "REMOVE"


class ChangeOpError(ValueError):
    """A caller-safe, deterministic rejection of a malformed / unsafe Change-Op set.

    Raised BEFORE any ``update_item`` so the service (tasks 2.2/2.3) can surface an intelligible
    400 (steering 35/39 — no raw internals). Covers: an empty op list, a malformed op shape, an
    unknown action, a blank/empty path segment, and — the important one — OVERLAPPING paths in the
    same request (the "document paths overlap" class DynamoDB would otherwise reject opaquely).
    """


class StaleVersionError(RuntimeError):
    """The version-conditional write failed — the row changed under the caller (design D5, R6).

    Raised when DynamoDB rejects the single ``update_item`` with
    ``ConditionalCheckFailedException`` and the write is NOT a recognised idempotent replay. The
    service maps this to a caller-safe 409 "reload and retry" (task 4.1). No partial change was
    made — the whole op set is atomic (all-or-nothing)."""


class TruncationTripwireError(RuntimeError):
    """LAST-LINE DEFENSE: an ``apply_ops`` call would SILENTLY shrink the catalog / field set
    (spec 03 task 8.4 / R11.5) — refused before any write, nothing persisted.

    The Change-Op model already makes catalog truncation STRUCTURALLY hard (a path ``update_item``
    only writes the attributes the ops name, so a partial payload cannot replace a whole map —
    design C1/D1). This tripwire is the runtime backstop UNDERNEATH that guarantee: even if a LOGIC
    BUG upstream produced an op set that would reduce the stored group or field COUNT, the write is
    refused unless that reduction is EXPLAINED by an explicit whole-entry delete op in the SAME
    request. A legitimate ``delete_field`` / ``delete_group`` / ``reset_field`` (a ``REMOVE`` of a
    whole ``fields.<key>`` / ``overrides.<dotted>`` / ``functional_groups.<gkey>`` entry) is allowed
    — the count may drop by exactly what those deletes remove. A SILENT shrink (the projected count
    would fall with NO delete op accounting for it) is refused with a caller-safe message.

    This does NOT fire on GROWTH: the C6 ``ensure_skeleton`` create and the first write onto an
    empty skeleton go empty→populated (an increase), and the migration whole-row write never goes
    through ``apply_ops``. Only a net REDUCTION not covered by explicit deletes trips it."""
