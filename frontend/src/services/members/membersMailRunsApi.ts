/**
 * Members Module API - send-run status / history (R9).
 *
 * Split out of `membersResourceApi.ts` (code-quality-fixes-2026-12-01 task 10): a pure
 * structural move, no behaviour change. The module stays the ONE barrel for the members
 * resource group and re-exports every name here, so no caller or test import changed.
 * See the original module header + the per-wrapper docs for the full contract.
 */

import type {
  MailRunDetail,
  MailRunFailure,
  MailRunStatus,
  MailFailureStatus,
  MailRunSummary,
  MemberDeliveryMode,
} from '../../types/members';
import { getJson, deleteJson, unwrapData } from './membersApiClient';
// ============================================================================
// Send-run status / history (R9, mail-spec task 3.2/3.3)
//
// The pull-model status surface: READ the send-run records the enqueue + worker
// write (R9.1/R9.6) and render them on a screen. Two routes, role-scoped
// SERVER-SIDE (R9.3 — a plain user sees only their OWN runs, a Tenant_Admin sees
// ALL the tenant's); the frontend never decides scope, it only displays what the
// edge returns:
//   - GET /members/mail-runs           → the tenant's run tallies, newest first
//   - GET /members/mail-runs/{run_id}  → one run's tally + its FAILURE drill-down
//
// Both are enveloped `{ data: ... }`; the edge already strips the DynamoDB
// plumbing keys (tenant_id / sk / ttl) and encodes Decimal counts as ints, so
// these mappers only translate snake_case → camelCase. HONESTY OF STATUS (R9.4):
// `sent` is "SES ACCEPTED", never "delivered" — the labelling lives in the
// screen, not here.
// ============================================================================

/** The raw backend `mailrun#` tally (snake_case, plumbing keys already stripped). */
interface RawMailRun {
  run_id?: string;
  mode?: MemberDeliveryMode;
  triggered_by?: string | null;
  recipient_count?: number;
  status?: MailRunStatus;
  sent?: number;
  failed?: number;
  created_at?: string;
  updated_at?: string;
}

/** The raw backend `mailrecipient#` FAILURE sub-record (snake_case). */
interface RawMailRunFailure {
  address?: string;
  status?: MailFailureStatus;
  reason?: string | null;
  message_id?: string | null;
}

/** The raw backend single-run read: one tally + its FAILURE drill-down. */
interface RawMailRunDetail {
  run?: RawMailRun;
  failures?: RawMailRunFailure[];
}

/** Coerce a value to a non-negative integer count (defensive; absent/NaN → 0). */
function toCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

/** Map a raw backend run tally to the camelCase {@link MailRunSummary}. */
function mapMailRun(raw: RawMailRun): MailRunSummary {
  return {
    runId: raw.run_id ?? '',
    mode: raw.mode ?? 'per_recipient',
    triggeredBy:
      typeof raw.triggered_by === 'string' && raw.triggered_by
        ? raw.triggered_by
        : null,
    recipientCount: toCount(raw.recipient_count),
    status: raw.status ?? 'queued',
    sent: toCount(raw.sent),
    failed: toCount(raw.failed),
    createdAt: typeof raw.created_at === 'string' ? raw.created_at : '',
    updatedAt: typeof raw.updated_at === 'string' ? raw.updated_at : '',
  };
}

/** Map a raw backend FAILURE sub-record to the camelCase {@link MailRunFailure}. */
function mapMailRunFailure(raw: RawMailRunFailure): MailRunFailure {
  return {
    address: typeof raw.address === 'string' ? raw.address : '',
    status: raw.status ?? 'failed',
    reason: typeof raw.reason === 'string' && raw.reason ? raw.reason : null,
    messageId:
      typeof raw.message_id === 'string' && raw.message_id
        ? raw.message_id
        : null,
  };
}

/**
 * GET /members/mail-runs — list the tenant's send-run tallies, newest first
 * (mail-spec R9.2). The list feeds the status/history screen's run list; each
 * row carries the aggregated outcome ("198 sent, 2 failed", R9.2) and is
 * expandable into its FAILURE drill-down via {@link getMailRun}.
 *
 * ROLE-SCOPED SERVER-SIDE (R9.3): a plain user receives only the runs THEY
 * triggered; a Tenant_Admin receives ALL the tenant's runs. The frontend never
 * filters by owner — it renders exactly what the edge returns. Unwraps the
 * `{ data: [...] }` envelope and maps each entry to {@link MailRunSummary}.
 */
export async function listMailRuns(): Promise<MailRunSummary[]> {
  const payload = await getJson<unknown>('/members/mail-runs');
  const rows = unwrapData<unknown>(payload);
  const list = Array.isArray(rows) ? (rows as RawMailRun[]) : [];
  return list.map(mapMailRun);
}

/**
 * GET /members/mail-runs/{runId} — one run's tally + its FAILURE drill-down
 * (mail-spec R9.2). Backs the status screen's per-run expand: the aggregated
 * tally plus the per-recipient FAILURES (only failures are stored — a success is
 * counted in the tally, never listed, per the design's failure-only sub-records).
 *
 * ROLE-SCOPED SERVER-SIDE (R9.3): a plain user may drill ONLY into a run they
 * triggered — a run owned by another user (or an absent run) comes back 404,
 * surfaced to the caller via `handleResponse` → {@link ApiError}; a Tenant_Admin
 * may drill into any tenant run. Unwraps the `{ data: { run, failures } }`
 * envelope and maps both halves to camelCase.
 */
export async function getMailRun(runId: string): Promise<MailRunDetail> {
  const payload = await getJson<unknown>(
    `/members/mail-runs/${encodeURIComponent(runId)}`
  );
  const raw = unwrapData<RawMailRunDetail>(payload) ?? {};
  return {
    run: mapMailRun(raw.run ?? {}),
    failures: Array.isArray(raw.failures)
      ? raw.failures.map(mapMailRunFailure)
      : [],
  };
}

/**
 * DELETE /members/mail-runs/{runId} — manually delete one send-run status record
 * (mail-spec task 3.3, R9.6 retention). Removes the run tally AND all its FAILURE
 * sub-records in one tenant-pinned op; the status/history screen offers this as a
 * destructive action (behind an explicit confirm, steering 32) to purge a run
 * before its 90-day TTL fires.
 *
 * ROLE-SCOPED SERVER-SIDE (R9.3): a plain user may delete ONLY a run they
 * triggered — a run owned by another user (or an absent run) comes back 404,
 * surfaced to the caller via `handleResponse` → {@link ApiError} (deliberately
 * indistinguishable so a scoped caller cannot probe for another user's runs); a
 * Tenant_Admin may delete any tenant run.
 */
export async function deleteMailRun(runId: string): Promise<void> {
  await deleteJson<unknown>(`/members/mail-runs/${encodeURIComponent(runId)}`);
}
