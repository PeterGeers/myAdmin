/**
 * Members Module API - schedules (R5).
 *
 * Split out of `membersResourceApi.ts` (code-quality-fixes-2026-12-01 task 10): a pure
 * structural move, no behaviour change. The module stays the ONE barrel for the members
 * resource group and re-exports every name here, so no caller or test import changed.
 * See the original module header + the per-wrapper docs for the full contract.
 */

import type { MemberSchedule, MemberScheduleCadence } from '../../types/members';
import {
  getJson,
  postJson,
  putJson,
  deleteJson,
  unwrapData,
} from './membersApiClient';
// ============================================================================
// Schedules (R5, design §2.3 / §3) — attach a recurring run to a set that HAS a
// delivery block. The Members module OWNS `schedule#<schedule_id>` records in
// DynamoDB (tenant-pinned); EventBridge Scheduler fires each schedule's cron and
// reuses the R4 execute-and-deliver path (task 5.2/5.3, built concurrently).
//
// The route contract is `GET/POST/PUT/DELETE /members/schedules[/{id}]`; a
// schedule carries `{ schedule_id, set_id, cron, enabled, created_by,
// created_at, updated_at }`. These wrappers unwrap the `{ data }` envelope and
// map the snake_case wire form to the camelCase `MemberSchedule`.
//
// Cadence ↔ cron: the editor offers a FRIENDLY cadence (monthly/weekly, design
// §5) and never shows a raw cron. `cadenceToCron` maps a cadence to the concrete
// EventBridge expression the backend stores; `cronToCadence` recovers the
// cadence for the editor when loading an existing schedule (an unrecognized cron
// falls back to `monthly` so the editor still opens).
// ============================================================================

/**
 * The concrete EventBridge cron expression each friendly cadence maps to (design
 * §5). `monthly` runs at 08:00 UTC on the 1st of every month; `weekly` runs at
 * 08:00 UTC every Monday. Kept as a single table so the forward and reverse
 * mappings (and the test) stay in lock-step.
 */
export const CADENCE_CRON: Record<MemberScheduleCadence, string> = {
  monthly: 'cron(0 8 1 * ? *)',
  weekly: 'cron(0 8 ? * MON *)',
};

/** The cadences offered, in display order (keeps the picker + mapping aligned). */
export const SCHEDULE_CADENCES: readonly MemberScheduleCadence[] = [
  'monthly',
  'weekly',
];

/**
 * Map a friendly {@link MemberScheduleCadence} to the backend cron expression
 * (design §5). The UI edits a cadence; this is the ONLY place a cron string is
 * produced for the wire.
 */
export function cadenceToCron(cadence: MemberScheduleCadence): string {
  return CADENCE_CRON[cadence];
}

/**
 * Recover the friendly {@link MemberScheduleCadence} from a stored cron
 * expression so the editor can seed its picker from an existing schedule. An
 * unrecognized expression falls back to `monthly` (the editor still opens; the
 * user can re-pick a cadence and save).
 */
export function cronToCadence(cron: string): MemberScheduleCadence {
  const normalized = (cron ?? '').trim();
  for (const cadence of SCHEDULE_CADENCES) {
    if (CADENCE_CRON[cadence] === normalized) {
      return cadence;
    }
  }
  return 'monthly';
}

/** The raw backend schedule shape (snake_case wire form, string ids). */
interface RawSchedule {
  schedule_id: string;
  set_id: string;
  cron: string;
  enabled?: boolean;
  created_by?: string;
  created_at?: string;
  updated_at?: string;
}

/** Map a raw backend schedule to the camelCase {@link MemberSchedule}. */
function mapSchedule(raw: RawSchedule): MemberSchedule {
  return {
    scheduleId: raw.schedule_id,
    setId: raw.set_id,
    cron: raw.cron,
    enabled: raw.enabled !== false,
    createdBy: typeof raw.created_by === 'string' ? raw.created_by : '',
    createdAt: typeof raw.created_at === 'string' ? raw.created_at : '',
    updatedAt: typeof raw.updated_at === 'string' ? raw.updated_at : '',
  };
}

/**
 * GET /members/schedules — list the tenant's schedules, narrowed to one set.
 *
 * The route returns ALL of the tenant's schedules; a saved set has at most one
 * schedule in this UI, so callers pass the `setId` and this returns only the
 * schedules for that set. Unwraps the `{ data: [...] }` envelope and maps each
 * entry. Tenant-scoped by the Lambda.
 */
export async function listSchedulesForSet(setId: string): Promise<MemberSchedule[]> {
  const payload = await getJson<unknown>('/members/schedules');
  const rows = unwrapData<unknown>(payload);
  const list = Array.isArray(rows) ? (rows as RawSchedule[]) : [];
  return list
    .filter((raw) => raw && raw.set_id === setId)
    .map(mapSchedule);
}

/**
 * POST /members/schedules — create a schedule for a set (R5). The body carries
 * only domain fields (`set_id`, `cron`, `enabled`); `tenant_id`/`created_by`
 * come from the verified token server-side (design §3), never the body. The gate
 * is `members:admin` OR (`members:write` + all-regions) — the backend is
 * authoritative; the UI only offers the action to a capable caller.
 */
export async function createSchedule(
  setId: string,
  cadence: MemberScheduleCadence,
  enabled: boolean
): Promise<MemberSchedule> {
  const payload = await postJson<unknown>('/members/schedules', {
    set_id: setId,
    cron: cadenceToCron(cadence),
    enabled,
  });
  return mapSchedule(unwrapData<RawSchedule>(payload));
}

/**
 * PUT /members/schedules/{id} — update an existing schedule's cadence/enabled
 * state (R5). Same gate as create.
 */
export async function updateSchedule(
  scheduleId: string,
  cadence: MemberScheduleCadence,
  enabled: boolean
): Promise<MemberSchedule> {
  const payload = await putJson<unknown>(
    `/members/schedules/${encodeURIComponent(scheduleId)}`,
    { cron: cadenceToCron(cadence), enabled }
  );
  return mapSchedule(unwrapData<RawSchedule>(payload));
}

/** DELETE /members/schedules/{id} — remove a schedule (R5). Same gate. */
export async function deleteSchedule(scheduleId: string): Promise<void> {
  await deleteJson<unknown>(
    `/members/schedules/${encodeURIComponent(scheduleId)}`
  );
}
