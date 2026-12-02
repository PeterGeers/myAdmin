/**
 * Members Module API — members resource group (task 5, pure move).
 *
 * The bulk of the Members seam: member CRUD + export, membership
 * create, the saved analytics-sets (incl. the dedicated delivery
 * route, deliver-now, and ad-hoc mail send), the send-run status/history
 * surface, schedules, and the per-user preferred list.
 *
 * Extracted verbatim from `membersApiService.ts`; behaviour unchanged. See the
 * original module header + the per-wrapper docs for the full contract.
 *
 * _Requirements: R7.3, R7.4_
 */

import type { Member } from '../../types/members';
import {
  getJson,
  postJson,
  putJson,
  deleteJson,
  unwrapData,
} from './membersApiClient';
import type { MembersPageSize } from './membersPageSize';
// ============================================================================
// Member flattening
//
// Member records are NESTED (`personal`/`membership`/`scope_values`), not flat.
// These helpers normalise them so the page/types keep their flat-shape reads.
// ============================================================================

/**
 * The `personal` bucket of a nested member record. The module stores fixed
 * personal fields under their REAL keys (`first_name`/`last_name`/`email`/...),
 * not the legacy `name`/`contact` aliases. `display_name`/`name_infix` are
 * optional convenience/derived keys used to build the table's `name` column.
 */
interface NestedPersonal {
  display_name?: string;
  first_name?: string;
  name_infix?: string;
  last_name?: string;
  email?: string;
  [key: string]: unknown;
}

/** The nested member record shape as returned by the module (pre-flatten). */
interface NestedMemberRecord {
  member_id?: string;
  personal?: NestedPersonal | null;
  membership?: {
    membership_id?: string;
    member_number?: string;
    membership_type?: string;
    status?: string;
  } | null;
  //: The tenant OVERLAY bucket — where region now lives as a plain scalar
  //: (`overlay.region`) since s5d retired the `scope_values` bucket.
  overlay?: Record<string, unknown> | null;
  //: LEGACY (retired s5d) — kept only as a fallback so an old-shaped record still resolves.
  scope_values?: { region?: string[] } | null;
  [key: string]: unknown;
}

/**
 * Build the `name` display value from the REAL personal shape.
 *
 * Prefers an explicit `display_name`; else joins `first_name`/`name_infix`/
 * `last_name` (dropping blanks); else falls back to whichever single name part
 * is present. Returns `undefined` when nothing is available so callers/render
 * fall through to the placeholder dash.
 */
function personalDisplayName(personal: NestedPersonal | null | undefined): string | undefined {
  if (!personal) return undefined;
  if (personal.display_name) return personal.display_name;
  const joined = [personal.first_name, personal.name_infix, personal.last_name]
    .filter(Boolean)
    .join(' ')
    .trim();
  if (joined) return joined;
  return personal.first_name || personal.last_name || undefined;
}

/**
 * Normalise a member record to the `Member` shape the page/types read, WITHOUT
 * discarding the nested storage buckets.
 *
 * The bug this fixes: the previous implementation DESTRUCTURED OUT
 * `personal`/`membership`/`scope_values`, so the returned object no longer
 * carried those buckets — and the shared `valueFor(member, group, key)`
 * accessor (used by the view modal AND the overview table cells) reads
 * `member[group][key]` first, then falls back to `member[key]`. With the
 * buckets gone AND no flat aliases for the fixed personal/membership fields
 * (first_name, last_name, birth_date, street, joined_date, ...), every fixed
 * field resolved to nothing → a dash. Only `overlay`/top-level scalars (which
 * rode along in `...rest`) displayed.
 *
 * The fix: spread the WHOLE record (`...rec`) so `personal`/`membership`/
 * `overlay`/`scope_values` survive intact for the nested-first accessor, then
 * layer the flat CONVENIENCE keys the default table columns read
 * (`name`/`email`/`status`/`membership_type`/`member_number`/`membership_id`/
 * `region`) ON TOP — now mapped to the REAL nested shape.
 *
 * @param raw - The (possibly nested) member record from the API.
 * @returns The normalised `Member` (nested buckets retained + flat aliases).
 */
function flattenMember(raw: unknown): Member {
  const rec = (raw ?? {}) as NestedMemberRecord;
  const { personal, membership, overlay, scope_values } = rec;

  // Region is a PLAIN overlay scalar since s5d (`member.overlay.region`); the old
  // `scope_values.region` ARRAY bucket was retired. Read overlay first (the current shape),
  // fall back to the legacy array only for an old-shaped record. This flat alias is what the
  // table's `region_display` column + the region filter depend on (the modal reads the nested
  // `overlay.region` directly via `valueFor`, which is why the modal was never affected).
  const overlayRegion = overlay && typeof overlay === 'object' ? overlay.region : undefined;
  const legacyRegion = Array.isArray(scope_values?.region) ? scope_values?.region[0] : undefined;
  const region =
    typeof overlayRegion === 'string' && overlayRegion ? overlayRegion : legacyRegion;

  return {
    // Retain the nested buckets (personal/membership/overlay/scope_values) AND
    // any top-level scalars/overlay fields so the nested-or-flat `valueFor`
    // accessor can resolve fixed fields (personal.first_name, ...) and overlay
    // fields alike.
    ...rec,
    member_id: rec.member_id ?? '',
    // Convenience flat aliases for the table's default columns — mapped to the
    // REAL nested shape (personal.email, a composed display name), not the
    // stale personal.name/personal.contact keys that never existed.
    name: personalDisplayName(personal),
    email: personal?.email,
    status: membership?.status,
    membership_type: membership?.membership_type,
    member_number: membership?.member_number,
    // Surface the primary membership id (when the module returns one on the
    // nested `membership` object). A top-level `membership_id` on the record
    // still wins if present.
    membership_id: rec.membership_id ?? membership?.membership_id,
    region,
  } as Member;
}

// ============================================================================
// Typed route wrappers (component C7 + module API contract C13)
//
// Every wrapper unwraps the `{ data: ... }` envelope so callers get the payload,
// not the envelope. `listMembers`/`getMember` additionally flatten member
// records to the flat `Member` shape. The remaining wrappers keep their generic
// `<T>` signatures.
// ============================================================================

/**
 * GET /members — list members visible in the caller's allowed scopes.
 *
 * Unwraps the `{ data: [...] }` envelope, ensures the result is an array, and
 * flattens each nested member record to the flat `Member` shape. Returns a
 * `Member[]` regardless of the caller's generic `T` so the page's
 * `Array.isArray` check and flat field reads always resolve.
 *
 * LEGACY (no-paging) call shape — kept for every consumer that wants the full
 * scope-narrowed list without opting into DynamoDB cursor paging. For the
 * rows-per-page selector + cursor prev/next (Req 25) use {@link listMembersPage}.
 */
export async function listMembers<T = Member[]>(): Promise<T> {
  const payload = await getJson<unknown>('/members');
  const rows = unwrapData<unknown>(payload);
  const list = Array.isArray(rows) ? rows : [];
  return list.map(flattenMember) as unknown as T;
}

// ============================================================================
// Rows-per-page selector + DynamoDB cursor paging (Req 25, Task 1.17)
// ============================================================================

// The rows-per-page selector constants + type live in a standalone module
// (`membersPageSize`) so UI code imports them directly even when a test
// auto-mocks the `membersApiService` barrel. Re-exported here for barrel callers.
export {
  MEMBERS_FIXED_PAGE_SIZES,
  MEMBERS_PAGE_SIZE_MAX,
  MEMBERS_DEFAULT_PAGE_SIZE,
} from './membersPageSize';
export type { MembersPageSize } from './membersPageSize';

/** One cursor page of members + the opaque next-page cursor (`null` on the final page). */
export interface MembersCursorPage {
  /** The flattened member rows for this page (scope-narrowed server-side). */
  items: Member[];
  /**
   * The opaque next-page cursor to round-trip back on the NEXT request, or `null`
   * when this was the final page (no `LastEvaluatedKey` → Next disabled,
   * R25.5/R25.6). The client never parses it.
   */
  cursor: string | null;
}

/** Options for a cursor-paged members read (Req 25). */
export interface ListMembersPageOptions {
  /** The selected rows-per-page option (a fixed size or `'max'`). */
  pageSize: MembersPageSize;
  /** The opaque cursor from the previous page, or `null`/omitted for the first page. */
  cursor?: string | null;
}

/**
 * GET /members?page_size=&cursor= — ONE DynamoDB cursor page of members (Req 25).
 *
 * The rows-per-page selector + cursor prev/next read path. `pageSize` is sent as
 * `?page_size=` — a fixed option (50/100/250/500) becomes the DynamoDB Query
 * `Limit`; `'max'` omits the `Limit` so one page up to the natural ~1 MB boundary
 * is returned (R25.2/R25.3). `cursor` (an opaque wire string from a prior page)
 * is sent as `?cursor=` to resume AFTER that page; it is tenant-pinned + validated
 * server-side (a tampered/foreign cursor is a 400, never a cross-tenant read).
 *
 * The paged route returns an enveloped `{ data: { items, cursor } }` object (NOT
 * the bare array the legacy `listMembers` returns). We unwrap the envelope, flatten
 * each nested record to the flat `Member` shape, and surface the opaque next-page
 * `cursor` (`null` on the final page → Next disabled). Defensive on shape: a
 * missing/non-array `items` normalises to `[]`, a non-string `cursor` to `null`.
 */
export async function listMembersPage(
  options: ListMembersPageOptions
): Promise<MembersCursorPage> {
  const params = new URLSearchParams();
  params.set('page_size', String(options.pageSize));
  if (options.cursor) {
    params.set('cursor', options.cursor);
  }
  const payload = await getJson<unknown>(`/members?${params.toString()}`);
  const page = unwrapData<unknown>(payload);
  const bucket = (page ?? {}) as { items?: unknown; cursor?: unknown };
  const rows = Array.isArray(bucket.items) ? bucket.items : [];
  return {
    items: rows.map(flattenMember),
    cursor: typeof bucket.cursor === 'string' && bucket.cursor ? bucket.cursor : null,
  };
}

/** POST /members/search — filtered member search. */
export async function searchMembers<T = unknown>(filters: unknown): Promise<T> {
  return unwrapData<T>(await postJson<unknown>('/members/search', filters));
}

/**
 * GET /members/{member_id} — a single member.
 *
 * Unwraps the `{ data: {...} }` envelope and flattens the nested record.
 */
export async function getMember<T = Member>(memberId: string): Promise<T> {
  const payload = await getJson<unknown>(`/members/${encodeURIComponent(memberId)}`);
  const record = unwrapData<unknown>(payload);
  return flattenMember(record) as unknown as T;
}

/** POST /members — create a member. */
export async function createMember<T = unknown>(body: unknown): Promise<T> {
  return unwrapData<T>(await postJson<unknown>('/members', body));
}

/** PUT /members/{member_id} — update a member. */
export async function updateMember<T = unknown>(memberId: string, body: unknown): Promise<T> {
  return unwrapData<T>(await putJson<unknown>(`/members/${encodeURIComponent(memberId)}`, body));
}

/** DELETE /members/{member_id} — delete a member. */
export async function deleteMember<T = unknown>(memberId: string): Promise<T> {
  return unwrapData<T>(await deleteJson<unknown>(`/members/${encodeURIComponent(memberId)}`));
}

/**
 * GET /members/export — export the caller's members (scope-narrowed server-side).
 *
 * The `export_members` module action is AUTHORITATIVE for scope + resolved
 * fields: it returns the same list-of-records shape as `GET /members`, already
 * narrowed to the caller's scope server-side (R5.6, R8.7 — the SPA never invents
 * scope). We unwrap the `{ data: [...] }` envelope and flatten each nested
 * record to the flat `Member` shape (exactly like `listMembers`) so callers can
 * serialize the resolved flat + overlay keys straight to CSV. Returns a
 * `Member[]` regardless of the caller's generic `T`.
 */
export async function exportMembers<T = Member[]>(): Promise<T> {
  const payload = await getJson<unknown>('/members/export');
  const rows = unwrapData<unknown>(payload);
  const list = Array.isArray(rows) ? rows : [];
  return list.map(flattenMember) as unknown as T;
}

/** POST /members/{member_id}/memberships — create a membership for a member. */
export async function createMembership<T = unknown>(memberId: string, body: unknown): Promise<T> {
  return unwrapData<T>(
    await postJson<unknown>(`/members/${encodeURIComponent(memberId)}/memberships`, body)
  );
}
// ============================================================================
// Per-resource-family modules (code-quality-fixes-2026-12-01 task 10)
//
// This module is the ONE barrel for the members resource group: the analytics-sets,
// send-run, schedules and preferred-list families live in their own modules next to this
// one and are re-exported here, so every `membersResourceApi` import keeps resolving.
// ============================================================================

export * from './membersAnalyticsApi';
export * from './membersMailRunsApi';
export * from './membersSchedulesApi';
export * from './membersPreferredListApi';
