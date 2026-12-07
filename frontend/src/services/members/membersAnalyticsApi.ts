/**
 * Members Module API - member analytics-sets (saved pivot/list definitions, delivery, ad-hoc send).
 *
 * Split out of `membersResourceApi.ts` (code-quality-fixes-2026-12-01 task 10): a pure
 * structural move, no behaviour change. The module stays the ONE barrel for the members
 * resource group and re-exports every name here, so no caller or test import changed.
 * See the original module header + the per-wrapper docs for the full contract.
 */

import {
  fromStored as labelOptionsFromStored,
  toStored as labelOptionsToStored,
} from '../../components/members/analytics/labelOptions';
import type { StoredLabelOptions } from '../../components/members/analytics/labelOptions';
import type {
  DeliveryRunResult,
  MemberAnalyticsSet,
  MemberAnalyticsSetSummary,
  MemberDelivery,
  MemberDeliveryAttachment,
  MemberDeliveryMode,
} from '../../types/members';
import type { PivotConfig } from '../../types/pivot';
import { fromBackendConfig, toBackendConfig } from '../pivotService';
import {
  getJson,
  postJson,
  putJson,
  deleteJson,
  unwrapData,
} from './membersApiClient';
// ============================================================================
// Member analytics-sets (saved pivot/list definitions, F-012)
//
// The Members module OWNS member saved-sets in DynamoDB now, replacing the Flask
// `/api/pivot/models` (MySQL) store for the member saved-set path (F-012). These
// wrappers unwrap the `{ data }` envelope and convert the backend snake_case
// `definition` <-> the camelCase `PivotConfig` via `toBackendConfig` /
// `fromBackendConfig` (reused from `pivotService`). The backend `set_id` is a
// STRING (server-chosen uuid4 hex), mapped to the summary/full shape's `id`.
// ============================================================================

/**
 * The raw backend `delivery` block (R3, design §2.1) — the snake_case STORED/wire
 * form the SAM entity persists: `{ mode, template_id, attachment, recipients,
 * label_options }`. `label_options` is the shared snake_case {@link StoredLabelOptions}
 * (one label-options model with R6 — task 6.3). Absent/`null` on a set with no
 * delivery (a legacy set).
 */
interface RawDelivery {
  mode: 'per_recipient' | 'to_fixed';
  template_id?: string | null;
  attachment?: 'csv' | 'pdf_labels' | null;
  recipients?: string[] | null;
  label_options?: Partial<StoredLabelOptions> | null;
}

/** The raw backend analytics-set shape (snake_case `definition`, string `set_id`). */
interface RawAnalyticsSet {
  set_id: string;
  name: string;
  kind: 'count' | 'list';
  definition: Record<string, unknown>;
  delivery?: RawDelivery | null;
  created_at: string;
  updated_at: string;
}

/**
 * Map a stored (snake_case) `delivery` block to the camelCase {@link MemberDelivery},
 * the frontend ↔ backend set mapper's delivery half (R3, design §2.1). Returns
 * `undefined` for an absent/`null` block (a set with no delivery) so the field is
 * simply omitted on the resolved set.
 *
 * The `label_options` sub-block is loaded via the shared model's
 * {@link labelOptionsFromStored} — the SAME label-options model R6 uses, never a
 * fork (task 6.3). It is carried only when the attachment is `pdf_labels`.
 */
export function deliveryFromBackend(raw?: RawDelivery | null): MemberDelivery | undefined {
  if (!raw || (raw.mode !== 'per_recipient' && raw.mode !== 'to_fixed')) {
    return undefined;
  }
  const attachment = raw.attachment ?? null;
  return {
    mode: raw.mode,
    templateId: raw.template_id ?? null,
    attachment,
    recipients: Array.isArray(raw.recipients) ? raw.recipients : [],
    labelOptions:
      attachment === 'pdf_labels'
        ? labelOptionsFromStored(raw.label_options ?? null)
        : null,
  };
}

/**
 * Map a camelCase {@link MemberDelivery} to the stored (snake_case) `delivery`
 * block the backend persists (R3, design §2.1) — the inverse of
 * {@link deliveryFromBackend}, used when writing a set's delivery (task 3.3/3.4).
 *
 * `per_recipient` stores NO recipients (addresses resolve from the dataset at run
 * time — design §2.1); `to_fixed` stores the explicit list. `label_options` is
 * emitted (via the shared model's {@link labelOptionsToStored}) only for the
 * `pdf_labels` attachment, `null` otherwise.
 */
export function deliveryToBackend(delivery: MemberDelivery): RawDelivery {
  return {
    mode: delivery.mode,
    template_id: delivery.templateId ?? null,
    attachment: delivery.attachment ?? null,
    recipients: delivery.mode === 'to_fixed' ? delivery.recipients : [],
    label_options:
      delivery.attachment === 'pdf_labels' && delivery.labelOptions
        ? labelOptionsToStored(delivery.labelOptions)
        : null,
  };
}

/** Map a raw backend analytics-set to the full `MemberAnalyticsSet` (camelCase config). */
function mapAnalyticsSet(raw: RawAnalyticsSet): MemberAnalyticsSet {
  const delivery = deliveryFromBackend(raw.delivery);
  return {
    id: raw.set_id,
    name: raw.name,
    kind: raw.kind,
    definition: fromBackendConfig(raw.definition ?? {}),
    ...(delivery ? { delivery } : {}),
    created_at: raw.created_at,
    updated_at: raw.updated_at,
  };
}

/**
 * GET /members/analytics-sets — list the tenant's member analytics-sets.
 *
 * Unwraps the `{ data: [...] }` envelope and maps each raw entry's
 * `{ set_id, name, kind }` to the summary `{ id, name, kind }` shape. The list is
 * already member-only + tenant-scoped by the Lambda (no client-side filter).
 */
export async function listAnalyticsSets(): Promise<MemberAnalyticsSetSummary[]> {
  const payload = await getJson<unknown>('/members/analytics-sets');
  const rows = unwrapData<unknown>(payload);
  const list = Array.isArray(rows) ? (rows as RawAnalyticsSet[]) : [];
  return list.map((raw) => ({
    id: raw.set_id,
    name: raw.name,
    kind: raw.kind,
    // Surface whether the set has a stored delivery block (R3) so the UI can gate
    // the Schedule action (R5) off the list feed — a schedule needs a delivery.
    hasDelivery: deliveryFromBackend(raw.delivery) !== undefined,
  }));
}

/** GET /members/analytics-sets/{id} — a single analytics-set (full definition). */
export async function getAnalyticsSet(id: string): Promise<MemberAnalyticsSet> {
  const payload = await getJson<unknown>(
    `/members/analytics-sets/${encodeURIComponent(id)}`
  );
  return mapAnalyticsSet(unwrapData<RawAnalyticsSet>(payload));
}

/** POST /members/analytics-sets — create a new analytics-set. */
export async function saveAnalyticsSet(
  name: string,
  config: PivotConfig,
  kind: 'count' | 'list'
): Promise<MemberAnalyticsSet> {
  const payload = await postJson<unknown>('/members/analytics-sets', {
    name,
    kind,
    definition: toBackendConfig(config),
  });
  return mapAnalyticsSet(unwrapData<RawAnalyticsSet>(payload));
}

/** PUT /members/analytics-sets/{id} — update an existing analytics-set. */
export async function updateAnalyticsSet(
  id: string,
  name: string,
  config: PivotConfig,
  kind: 'count' | 'list'
): Promise<MemberAnalyticsSet> {
  const payload = await putJson<unknown>(
    `/members/analytics-sets/${encodeURIComponent(id)}`,
    { name, kind, definition: toBackendConfig(config) }
  );
  return mapAnalyticsSet(unwrapData<RawAnalyticsSet>(payload));
}

/** DELETE /members/analytics-sets/{id} — delete an analytics-set. */
export async function deleteAnalyticsSet(id: string): Promise<void> {
  await deleteJson<unknown>(`/members/analytics-sets/${encodeURIComponent(id)}`);
}

/**
 * PUT /members/analytics-sets/{id}/delivery — set/replace a saved set's optional
 * `delivery` block (R3, design §3; route built concurrently in task 3.3). This is
 * the DEDICATED delivery route: the create/update set bodies (`saveAnalyticsSet`/
 * `updateAnalyticsSet`) deliberately do NOT carry delivery — only this route
 * writes it. The gate is `members:export` + the existing scope (a stored delivery
 * can send only what the user could already export — no new permission).
 *
 * The camelCase {@link MemberDelivery} is mapped to the stored snake_case block
 * via {@link deliveryToBackend} (which also projects the shared `label_options`
 * for a `pdf_labels` attachment and stores NO recipients for `per_recipient`).
 * Returns the updated set with its resolved delivery block.
 */
export async function putAnalyticsSetDelivery(
  id: string,
  delivery: MemberDelivery
): Promise<MemberAnalyticsSet> {
  // The backend reads the request body AS the delivery block itself
  // (`_write_body(request)` → the entity's `{mode, template_id, attachment,
  // recipients, label_options}`). Send the BARE block — NOT wrapped in
  // `{ delivery: ... }` (a wrapper makes `mode` absent → 422
  // `errors.analyticsset.delivery`).
  const payload = await putJson<unknown>(
    `/members/analytics-sets/${encodeURIComponent(id)}/delivery`,
    deliveryToBackend(delivery)
  );
  return mapAnalyticsSet(unwrapData<RawAnalyticsSet>(payload));
}

/**
 * DELETE /members/analytics-sets/{id}/delivery — clear a saved set's `delivery`
 * block (R3, design §3). Same gate as the PUT. The set itself is kept; only the
 * optional delivery instruction is removed (the set reverts to no stored delivery
 * and loads like a legacy set).
 */
export async function deleteAnalyticsSetDelivery(id: string): Promise<void> {
  await deleteJson<unknown>(
    `/members/analytics-sets/${encodeURIComponent(id)}/delivery`
  );
}

/** The raw snake_case 202 receipt the SAM deliver route echoes (pre-camelCase map). */
interface RawDeliveryRunResult {
  run_id?: string;
  mode?: MemberDeliveryMode;
  enqueued?: number;
  skipped_no_address?: number;
  job_ids?: string[];
}

/**
 * POST /members/analytics-sets/{id}/deliver — RUN a saved set's stored delivery
 * NOW (mail-spec R3.1/R3.2). This is the interactive "deliver now" trigger: the
 * gap it closes is that the SAM deliver route already existed but had NO frontend
 * caller (R3.2). It is a THIN enqueue — the route resolves the set's stored
 * delivery, runs the SYNCHRONOUS pre-send certification gate, builds the send
 * job(s) and ENQUEUES them (a worker performs the actual SES send); it NEVER
 * blocks on the send, returning a 202 ACCEPTED receipt (R3.5).
 *
 * The body is empty — the delivery to run is the set's STORED `delivery` block
 * (recipients + optional CSV attachment), not an ad-hoc body (that is the
 * separate `POST /members/mail/send` route). The gate is `members:export` + the
 * existing scope (server-authoritative).
 *
 * Error contract (surfaced by the caller via `applyApiError`, API standard v1.0):
 *   - 422 `errors.analyticsset.delivery.notConfigured` — the set has no stored
 *     delivery to run (R3.4: a clear error, never a silent no-op);
 *   - 422 `errors.mail.notCertified` (with a typed `reason`) — the tenant's mail
 *     sender is not certified/enabled, refused BEFORE enqueue, no substitute
 *     sender (R4.2/R5.2) — the caller shows the clear bilingual "contact your
 *     administrator" message + action.
 *
 * @returns The accepted/queued receipt (run id, mode, enqueued count, skipped,
 *   job ids) the UI surfaces as a "queued, N recipients" acknowledgment (R3.5).
 */
export async function deliverAnalyticsSet(id: string): Promise<DeliveryRunResult> {
  // No request body: the deliver route runs the set's STORED delivery block.
  const payload = await postJson<unknown>(
    `/members/analytics-sets/${encodeURIComponent(id)}/deliver`
  );
  return mapDeliveryRunResult(payload);
}

/** Shared mapper: the snake_case 202 receipt → the camelCase {@link DeliveryRunResult}. */
function mapDeliveryRunResult(payload: unknown): DeliveryRunResult {
  const raw = unwrapData<RawDeliveryRunResult>(payload) ?? {};
  return {
    runId: raw.run_id ?? '',
    mode: raw.mode ?? 'to_fixed',
    enqueued: typeof raw.enqueued === 'number' ? raw.enqueued : 0,
    skippedNoAddress:
      typeof raw.skipped_no_address === 'number' ? raw.skipped_no_address : 0,
    jobIds: Array.isArray(raw.job_ids) ? raw.job_ids : [],
  };
}

/**
 * The AD-HOC compose body for `POST /members/mail/send` (mail-spec R1/R2, design "two thin
 * routes, ONE shared send service"). The camelCase mirror of the SAM `AdHocMailBody`
 * (`sam/members/domain/execute_and_deliver.py`): the stateless interactive send carries the
 * compose's OWN inputs — the current result rows + the typed recipients / template / attachment —
 * rather than a saved set + stored delivery block.
 *
 * Field-by-field (what the route reads off the JSON body):
 *   - `mode`         — `per_recipient` (mail each result row individually, address resolved from
 *                      the row) or `to_fixed` (one message to the fixed `recipients` list).
 *   - `result_rows`  — the CURRENT result rows the compose is sending (already pivoted
 *                      client-side). Required for `per_recipient` (the per-member address resolves
 *                      from each row); for `to_fixed` the rows are the attachment source.
 *   - `recipients`   — the typed fixed recipient list (e.g. a handling agent). `to_fixed` ONLY;
 *                      ignored for `per_recipient` (whose addresses come from the rows).
 *   - `template_id`  — the selected stored template to render (merge body per recipient /
 *                      covering mail body), or omitted when the compose carries none.
 *   - `attachment`   — the `to_fixed` attachment kind (`csv` / `pdf_labels`) or omitted. The
 *                      WORKER builds the attachment bytes from `result_rows` on the SAM plane —
 *                      the frontend never ships base64 blobs (steering 35: the frontend only
 *                      triggers + displays, never produces/sends the mail payload itself).
 *   - `label_options`— the `pdf_labels` options block (snake_case stored shape), when the
 *                      attachment is labels; omitted otherwise.
 *   - `recipient_field` — an optional dotted path overriding the per-recipient address column
 *                      (defaults server-side to `personal.email`).
 *
 * `tenant_id` + Reply-To are derived SERVER-SIDE from the verified JWT (verify-before-trust,
 * R4.3/Property 3) — they are NEVER sent on this body.
 */
export interface AdHocMailBody {
  mode: MemberDeliveryMode;
  result_rows?: Array<Record<string, unknown>>;
  recipients?: string[];
  template_id?: string | null;
  attachment?: MemberDeliveryAttachment | null;
  label_options?: Partial<StoredLabelOptions> | null;
  recipient_field?: string | null;
  /**
   * Explicit operation knobs (design D1): target one|rows|list, merge per_target|single|none.
   * Optional — when omitted the backend derives them from `mode` (backward-compatible).
   */
  target?: 'one' | 'rows' | 'list';
  merge?: 'per_target' | 'single' | 'none';
  /**
   * The compose-provided CC list (R6). Addresses; a `{{…}}` placeholder is allowed and rendered
   * per recipient on-plane (e.g. `secretaris.{{scope_slug}}@h-dcn.nl`). The worker de-dupes it
   * against To + the tenant default.
   */
  cc?: string[];
  /** The named result row for target 'one' + merge 'single' (member id); omitted → first row. */
  single_row_id?: string | null;
  /**
   * The composed subject, as plain text. Carried alongside `body_html` so an
   * ad-hoc compose that is NOT backed by a stored `template_id` still transmits
   * the user's authored message (not only the template renders it server-side).
   */
  subject?: string;
  /**
   * The composed mail body as **sanitized** HTML (XSS-stripped client-side before
   * it ever leaves the browser — CodeQL `js/xss-through-dom`). The compose must
   * never ship active content (`<script>`, `onerror=`, `javascript:` URLs) that a
   * recipient could receive; the frontend sanitizes the authored body here so the
   * send path and the preview are stripped by the SAME seam.
   */
  body_html?: string;
  /**
   * An optional free-form LABEL folded into the audit + the stable job id
   * (defaults server-side to `"adhoc"`). NOT a saved-set key — an ad-hoc send has
   * no set; this is only an audit tag (R8.1).
   */
  set_id?: string;
}

/**
 * POST /members/mail/send — send an AD-HOC interactive compose NOW (mail-spec R1/R2). This is
 * the core plane-correction of task 2.3: the interactive pivot "Mail" compose now flows on the
 * SAM plane (`React → API Gateway → Members Lambda → SQS → worker → SES`) with per-tenant sender
 * resolution, REPLACING the old Flask `POST /api/members/mail-set` route that sent from the wrong
 * (`jabaki.nl`) sender (R1.1/R1.2 — Members mail must not touch Flask).
 *
 * Like {@link deliverAnalyticsSet} this is a THIN enqueue: the route runs the SYNCHRONOUS
 * pre-send certification gate, builds the send job(s) and ENQUEUES them (a worker performs the
 * actual SES send); it NEVER blocks on the send, returning a 202 ACCEPTED receipt
 * (`DeliveryRunResult`) the UI surfaces as a "queued, N recipients" acknowledgment.
 *
 * Error contract (surfaced by the caller via `applyApiError`, API standard v1.0):
 *   - 422 `errors.mail.notCertified` — the tenant's mail sender is not certified/enabled, refused
 *     BEFORE enqueue, no substitute sender (R4.2/R5.2);
 *   - 422 (invalid body) — a malformed compose body (e.g. a `per_recipient` send carrying no
 *     result rows) is rejected at the edge.
 *
 * @param body - the ad-hoc compose body (see {@link AdHocMailBody}).
 * @returns the accepted/queued receipt (run id, mode, enqueued count, skipped, job ids).
 */
export async function sendAdHocMail(body: AdHocMailBody): Promise<DeliveryRunResult> {
  const payload = await postJson<unknown>('/members/mail/send', body);
  return mapDeliveryRunResult(payload);
}
