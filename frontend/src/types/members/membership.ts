/** Members + the membership-type catalog and its effective-dated fee config. */

import type { LocalizedLabel } from './common';

/**
 * A single member as returned by `GET /members/{member_id}` (view modal) and,
 * in a flattened form, by `GET /members` (table rows).
 *
 * The module resolves a fixed base ⊕ tenant overlay, so beyond the known fixed
 * fields a member may carry arbitrary overlay fields keyed by the field-config
 * `key`. We model that with an index signature of `unknown` values.
 */
export interface Member {
  /** Stable member id (module-assigned). */
  member_id: string;
  /** Personal name (fixed base field). */
  name?: string;
  /** Contact email (fixed base field). */
  email?: string;
  /** Membership status — a plain, tenant-driven open enum field. */
  status?: string;
  /** Membership type key (see `MembershipType.key`). */
  membership_type?: string;
  /** Membership number (carried through from the nested record; optional). */
  member_number?: string;
  /**
   * The primary membership id (surfaced from the module's nested `membership`
   * record when present).
   */
  membership_id?: string;
  /** The scope dimension the member belongs to (e.g. region "Noord"). */
  region?: string;
  /** Overlay + any additional module fields keyed by field-config key. */
  [key: string]: unknown;
}

/**
 * A flat row for the table. Extends {@link Member} with any promoted/derived
 * display values the page computes (kept as an index signature so the
 * filter/sort framework — which operates on `Record<string, any>` — is happy).
 */
export interface MemberRow extends Member {
  /** Display value for the subgroup/region badge column. */
  region_display?: string;
}

/**
 * A membership-type catalog entry (`GET /membership-types`). Mirrors the SAM
 * domain `MembershipTypeEntry` ({@link https} `sam/members/domain/membership_type_catalog.py`):
 * `{ tenant_id, type_code, label{nl,en}, active, order }`. Only the fields the
 * page/dropdowns/management surface read are modeled here (`tenant_id` is
 * server-derived and never surfaced to the client).
 */
export interface MembershipType {
  /**
   * The catalog reference code the member record stores in `membership_type`.
   * This is the AUTHORITATIVE field the Members API returns (`GET /membership-types`
   * serializes `type_code`). It is the dropdown option value.
   */
  type_code?: string;
  /**
   * Legacy/alias for {@link type_code}. Older callers/tests used `key`; the API emits
   * `type_code`. Kept optional so both shapes resolve (options prefer `type_code`).
   */
  key?: string;
  /** Human label (localized {@link LocalizedLabel} `{nl,en}` or plain string). */
  label?: string | LocalizedLabel;
  /** Whether the type is currently active (for active-only dropdowns). */
  active?: boolean;
  /**
   * The catalog presentation order the management list surface sorts by
   * (`(order, type_code)`, R1.2). Integer; the server defaults it to `0`.
   */
  order?: number;
}

/**
 * The CREATE body for `POST /membership-types` (members:admin), the authoritative
 * write shape owned here and consumed by the service wrapper in
 * `services/members/membersConfigApi.ts`. Mirrors the SAM create route:
 * `{ type_code, label, order?, active? }`.
 *
 * `type_code` and `label` are REQUIRED (the server requires a non-blank `nl`
 * label — enforced pre-submit by UI task 2.3, authoritatively by the SAM
 * domain); `order`/`active` are optional (the server defaults `order=0`,
 * `active=true`). `tenant_id` is server-derived from the verified token and is
 * NEVER sent by the client.
 */
export interface MembershipTypeCreateBody {
  /** The stable catalog id (create-time only; immutable on edit). Non-blank, no `#`. */
  type_code: string;
  /** The bilingual label; a non-blank `nl` is required server-side. */
  label: LocalizedLabel;
  /** Presentation order (integer); server defaults to `0` when omitted. */
  order?: number;
  /** Active flag; server defaults to `true` when omitted. */
  active?: boolean;
}

/**
 * The UPDATE body for `PUT /membership-types/{type_code}` (members:admin), the
 * authoritative write shape owned here and consumed by the service wrapper in
 * `services/members/membersConfigApi.ts`. Mirrors the SAM update route:
 * `{ label?, order?, active? }`.
 *
 * `type_code` is the path param and the stable, immutable id — it is NOT part of
 * the update body (edit changes only `label`/`order`/`active`; R2.2).
 */
export interface MembershipTypeUpdateBody {
  /** The bilingual label; when present a non-blank `nl` is required server-side. */
  label?: LocalizedLabel;
  /** Presentation order (integer). */
  order?: number;
  /** Active flag. */
  active?: boolean;
}

/** One effective-dated fee period on a membership type (spec 50, R5). */
export interface MembershipFeePeriod {
  /** Free-form period label (e.g. "2026" or "2025/2026"). */
  period: string;
  /** The fee for the WHOLE period (money as served: a decimal string). */
  fee_per_period: string | number;
  /** ISO date (YYYY-MM-DD) the period starts. */
  start_date: string;
  /** ISO date (YYYY-MM-DD) the period ends. */
  end_date: string;
  /** `monthly` prorates a mid-period join; `none` charges the full period fee. */
  split_type: 'monthly' | 'none';
}

/** The money configured for ONE membership type (spec 50, R2). */
export interface MembershipFeeEntry {
  /** One-off fee for a NEW member (0 allowed). */
  registration_fee: string | number;
  /** Effective-dated history — non-overlapping, gap-free (validated on write). */
  periods: MembershipFeePeriod[];
}

/**
 * The tenant's whole fee catalog — `config#membership_fees` (spec 50, R2). Served by
 * `GET /members/config/membership_fees` (TenantAdmin) and authored whole-object through
 * `PUT /members/config/membership_fees`. Keyed by the SAME codes as the `membership_type`
 * field's inline `options` (a soft foreign key).
 */
export interface MembershipFeesCatalog {
  /** ISO-4217 code (default "EUR"). */
  currency: string;
  /** Rounding mode token (default "HALF_UP"). */
  rounding: string;
  /** Per-type money, keyed by membership-type code. */
  fees: Record<string, MembershipFeeEntry>;
}
