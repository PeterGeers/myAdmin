/**
 * Types for the Members PROJECTION status banner (Members/05).
 *
 * The banner reports the two record classes that are genuinely projected from the Flask/MySQL
 * plane into the module's governance projection — per-user role grants (`role#<email>#<role>`)
 * and per-user scope grants (`scopegrant#<email>#<dimension>`) — as delivered-versus-expected.
 *
 * It deliberately does NOT describe the `config#*` rows: those are authored and read by the SAM
 * plane itself (Members/02 + 04), so a "projection" status for them is vacuous. The module's own
 * loaded config version still rides the field-config payload (`FieldConfig.config_status`).
 *
 * Source of truth: `GET /api/tenant-admin/projection/status`
 * (`backend/src/services/projection_status_service.py`), design
 * `.kiro/specs/Members/05 - projection-status-banner-truth/design.md` §4.
 */

/** Per-dimension counts for the scope-grant class (e.g. `region`). */
export interface RecordClassDimensionCounts {
  /**
   * The tenant's own per-language label for the dimension (`config#scope` `label` map, e.g.
   * `{ nl: 'Regio', en: 'Region' }`). Absent/empty ⇒ the UI falls back to the dimension key.
   */
  label?: Record<string, string>;
  expected: number;
  delivered: number;
}

/** One projected record class's delivered-vs-expected state. */
export interface RecordClassStatus {
  /** Rows the MySQL system of record says should be projected. */
  expected: number;
  /** Rows BOTH present in the projection and still expected — the honest "N of M". */
  delivered: number;
  /** `expected - delivered` (never negative). */
  missing: number;
  /** Delivered rows provably older than their source row (source freshness, ODx4a). */
  stale: number;
  /** Rows still in the projection that the source no longer expects (removed-grant residue). */
  orphaned: number;
  /** True only when nothing is missing, stale or orphaned. */
  in_sync: boolean;
  /** Newest delivered version marker (a UTC ISO-8601 stamp or an integer), or null. */
  version_max: string | number | null;
  /** Per-dimension breakdown — scope grants only. */
  dimensions?: Record<string, RecordClassDimensionCounts>;
}

/** The status payload body (without the transport envelope). */
export interface ProjectionStatus {
  module?: string;
  /** Server clock at read time (UTC ISO-8601). */
  as_of?: string;
  record_classes: Record<string, RecordClassStatus>;
}