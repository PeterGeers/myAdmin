/**
 * Members Module API - per-user preferred list (R11.2).
 *
 * Split out of `membersResourceApi.ts` (code-quality-fixes-2026-12-01 task 10): a pure
 * structural move, no behaviour change. The module stays the ONE barrel for the members
 * resource group and re-exports every name here, so no caller or test import changed.
 * See the original module header + the per-wrapper docs for the full contract.
 */

import type { MemberPreferredList } from '../../types/members';
import { getJson, putJson, unwrapData } from './membersApiClient';
// ============================================================================
// Preferred list (per-user, R11.2 layer 2)
//
// One ordered list of TAGGED references per user, keyed server-side by the
// authenticated Cognito `sub` (user ≠ member — R11.1; the client never sends a
// `sub`). `preset:<key>` references a predefined preset (code), `set:<id>` a
// tenant-shared analytics-set. The backend returns `{ sub, refs, updated_at }`
// wrapped in the `{ data }` envelope; an unset list comes back with `refs: []`.
// ============================================================================

/** The raw backend preferred-list shape (`refs` ordered tagged references). */
interface RawPreferredList {
  sub?: string;
  refs?: unknown;
  updated_at?: string;
}

/** Coerce a raw backend preferred-list into the typed `MemberPreferredList`. */
function mapPreferredList(raw: RawPreferredList): MemberPreferredList {
  const refs = Array.isArray(raw.refs)
    ? raw.refs.filter((r): r is string => typeof r === 'string' && r.length > 0)
    : [];
  return {
    sub: typeof raw.sub === 'string' ? raw.sub : '',
    refs,
    updated_at: typeof raw.updated_at === 'string' ? raw.updated_at : '',
  };
}

/**
 * GET /members/analytics-sets/preferred — the current user's preferred list.
 *
 * Keyed server-side on the authenticated `sub`; returns `refs: []` when the user
 * has never saved a preferred list (empty is valid, not an error — R11.2).
 */
export async function getPreferredList(): Promise<MemberPreferredList> {
  const payload = await getJson<unknown>('/members/analytics-sets/preferred');
  return mapPreferredList(unwrapData<RawPreferredList>(payload));
}

/**
 * PUT /members/analytics-sets/preferred — replace the current user's preferred
 * list with `refs` (a FULL replace — exactly one list per user). Pass `[]` to
 * clear. The backend drops blank/non-string entries and stamps `updated_at`.
 */
export async function savePreferredList(
  refs: string[]
): Promise<MemberPreferredList> {
  const payload = await putJson<unknown>('/members/analytics-sets/preferred', {
    refs,
  });
  return mapPreferredList(unwrapData<RawPreferredList>(payload));
}
