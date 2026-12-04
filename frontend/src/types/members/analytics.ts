/** Member analytics sets, schedules and per-user preferred lists / columns. */

import type { PivotConfig } from '../pivot';
import type { MemberDelivery } from './mail';

/**
 * Summary of a member analytics-set as returned by `GET /members/analytics-sets`
 * (the list feed). The Members module now OWNS member saved-sets in DynamoDB
 * (F-012), replacing the Flask `/api/pivot/models` store — so the member
 * saved-set path goes through `membersApiService`, not `pivotService`.
 *
 * NOTE: `id` is the backend `set_id` — a STRING (a server-chosen uuid4 hex),
 * NOT the pivot models' numeric id.
 */
export interface MemberAnalyticsSetSummary {
  /** The backend `set_id` (string, server-chosen opaque id). */
  id: string;
  /** The user-authored set name. */
  name: string;
  /** `'count'` (aggregate) or `'list'` (filtered list). */
  kind: 'count' | 'list';
  /**
   * Whether the set carries a stored {@link MemberDelivery} block (R3). Surfaced
   * on the list feed so the UI can gate the "Schedule" action (R5 — a schedule
   * can only be attached to a set that HAS a delivery) without fetching the full
   * set. Absent on a legacy feed → treated as `false` (no delivery known).
   */
  hasDelivery?: boolean;
}

/**
 * A full member analytics-set as returned by `GET /members/analytics-sets/{id}`
 * (and by create/update). Carries the resolved `PivotConfig` definition (the
 * service converts the backend snake_case `definition` to the camelCase
 * `PivotConfig` via `fromBackendConfig`).
 */
export interface MemberAnalyticsSet {
  /** The backend `set_id` (string, server-chosen opaque id). */
  id: string;
  /** The user-authored set name. */
  name: string;
  /** `'count'` (aggregate) or `'list'` (filtered list). */
  kind: 'count' | 'list';
  /** The pivot/list definition (camelCase `PivotConfig`). */
  definition: PivotConfig;
  /**
   * The OPTIONAL stored delivery block (R3), or `undefined` on a set with no
   * delivery (the default; a legacy set loads without it).
   */
  delivery?: MemberDelivery;
  /** ISO-8601 UTC create timestamp. */
  created_at: string;
  /** ISO-8601 UTC last-update timestamp. */
  updated_at: string;
}

/**
 * The friendly cadence choices the schedule editor offers (R5, design §5). A
 * cadence maps to a concrete backend cron/rate expression via
 * `cadenceToCron`/`cronToCadence` in `membersApiService` — the UI never shows a
 * raw cron. `monthly` runs on the 1st of each month; `weekly` runs every Monday.
 */
export type MemberScheduleCadence = 'monthly' | 'weekly';

/**
 * A schedule attached to a saved set that HAS a delivery block (R5, design §2.3
 * / §3), the camelCase frontend mirror of the SAM `schedule#<schedule_id>`
 * record. A schedule can only be attached to a set with a stored `delivery` (the
 * editor is gated on it); the scheduled run reuses the R4 execute-and-deliver
 * path. Scheduling is gated to a tenant-wide-capable caller (`members:admin` OR
 * `members:write` + the all-regions grant) — the backend is authoritative, the
 * client only avoids offering a dead action.
 */
export interface MemberSchedule {
  /** The backend `schedule_id` (string, server-chosen opaque id). */
  scheduleId: string;
  /** The saved set this schedule runs (the set must have a delivery block). */
  setId: string;
  /** The EventBridge schedule expression (cron/rate) the backend persists. */
  cron: string;
  /** Whether the schedule is active; a disabled schedule does not fire. */
  enabled: boolean;
  /** Cognito `sub` of the creator (echoed by the backend; informational). */
  createdBy: string;
  /** ISO-8601 UTC create timestamp. */
  createdAt: string;
  /** ISO-8601 UTC last-update timestamp. */
  updatedAt: string;
}

/**
 * A user's preferred list of analytics-set references (R11.2 layer 2 — one list
 * per user, keyed by the authenticated Cognito `sub`, NOT a member id: user ≠
 * member, R11.1). `refs` is an ORDERED list of TAGGED references, never copies:
 * `set:<id>` points at a tenant-shared analytics-set (`set_id`). Dangling refs
 * (a set another user deleted) are skipped by the UI, not an error. A legacy
 * `preset:<key>` ref (the removed preset subsystem) is likewise skipped.
 */
export interface MemberPreferredList {
  /** The owning user's Cognito `sub` (echoed by the backend; informational). */
  sub: string;
  /** Ordered tagged references: `set:<id>` (legacy `preset:<key>` refs are ignored). */
  refs: string[];
  /** ISO-8601 UTC last-update timestamp (empty string when never saved). */
  updated_at: string;
}

/**
 * A user's chosen overview columns (R6 — Session Columns). Mirrors
 * {@link MemberPreferredList} 1:1 (`columns` ↔ `refs`): a PRIVATE, per-user,
 * tenant-scoped record keyed server-side by the authenticated Cognito `sub`
 * (user ≠ member, R11.1 — the client never sends a `sub`), storing an ORDERED
 * list of field-config KEYS (references, never copies of field/member data —
 * R6.6). `member_number` is implied/always-first and need not be stored (R7.3).
 * A key that no longer resolves (field removed/hidden) is skipped on read by
 * the UI, not an error. An unset list comes back empty (`columns: []`, R6.4).
 */
export interface MemberColumnPreferences {
  /** The owning user's Cognito `sub` (echoed by the backend; informational). */
  sub: string;
  /** Ordered field-config keys the user chose to show as columns. */
  columns: string[];
  /** ISO-8601 UTC last-update timestamp (empty string when never saved). */
  updated_at: string;
}
