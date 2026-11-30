/**
 * Membership-fee catalog model (spec 50, R14; steering 32/37) — PURE helpers for the TenantAdmin
 * fee editor: derive ONE ROW PER MEMBERSHIP TYPE (vocabulary ⊕ catalog), resolve the CURRENT
 * period, merge an edited entry back into the whole catalog, and validate periods the same way the
 * SAM write does (non-overlapping + gap-free). No React, no IO — trivially unit-testable.
 */
import type {
  EnumOptionConfig,
  FieldConfig,
  FieldConfigField,
  MembershipFeeEntry,
  MembershipFeePeriod,
  MembershipFeesCatalog,
} from '../../../types/members';

/** A selectable membership type (the `membership_type` field's inline `options`, R1). */
export interface MembershipFeeTypeChoice {
  value: string;
  label: string;
  allowed: boolean;
  order: number;
}

/** The coverage state of a type's periods relative to today (drives the status badge + sort). */
export type FeeStatusKey = 'current' | 'future' | 'missing';

/** One table row: a membership type plus its configured money (or "not configured"). */
export interface MembershipFeeRow {
  typeCode: string;
  label: string;
  allowed: boolean;
  entry: MembershipFeeEntry | null;
  currentPeriod: MembershipFeePeriod | null;
  configured: boolean;
  /**
   * Table-framework fields (filter + sort). The cells render FORMATTED strings; these carry the
   * currency-free decimal text (a user can filter "12"), the numeric value (money sorts
   * numerically — `useTableSort` only compares numbers as numbers), the range text, the ISO start
   * (sorts chronologically), and the status key/rank (an enum filter + a semantic order).
   */
  registrationText: string;
  registrationValue: number | null;
  currentFeeText: string;
  currentFeeValue: number | null;
  currentRange: string;
  currentStart: string | null;
  statusKey: FeeStatusKey;
  statusRank: number;
}

/** Semantic status order: a live fee first, a planned-only one next, unconfigured last. */
const STATUS_RANK: Record<FeeStatusKey, number> = { current: 0, future: 1, missing: 2 };

const MEMBERSHIP_TYPE_KEY = 'membership_type';

function labelOf(label: unknown, lang: 'nl' | 'en', fallback: string): string {
  if (typeof label === 'string' && label.trim()) return label;
  if (label && typeof label === 'object') {
    const rec = label as Record<string, unknown>;
    const v = rec[lang] ?? rec.en ?? rec.nl;
    if (typeof v === 'string' && v.trim()) return v;
  }
  return fallback;
}

/** The `membership_type` field's inline options, ordered `(order, value)` (R1, 03b). */
export function membershipTypeChoices(
  fieldConfig: FieldConfig | null | undefined,
  lang: 'nl' | 'en' = 'nl',
): MembershipFeeTypeChoice[] {
  const field = (fieldConfig?.fields ?? []).find(
    (f: FieldConfigField) => f.key === MEMBERSHIP_TYPE_KEY,
  );
  const raw = (field?.options ?? []) as Array<string | EnumOptionConfig>;
  const choices: MembershipFeeTypeChoice[] = [];
  raw.forEach((opt, i) => {
    if (typeof opt === 'string') {
      if (opt.trim()) choices.push({ value: opt, label: opt, allowed: true, order: i });
      return;
    }
    const value = typeof opt?.value === 'string' ? opt.value : '';
    if (!value) return;
    const allowed = (opt as { allowed?: boolean }).allowed !== false;
    const order = (opt as { order?: number }).order;
    choices.push({
      value,
      label: labelOf((opt as { label?: unknown }).label, lang, value),
      allowed,
      order: typeof order === 'number' ? order : i,
    });
  });
  return choices.sort((a, b) => a.order - b.order || a.value.localeCompare(b.value));
}

/** The period whose `[start_date, end_date]` contains `todayIso` (YYYY-MM-DD), or null. */
export function currentPeriodOf(
  entry: MembershipFeeEntry | null | undefined,
  todayIso: string,
): MembershipFeePeriod | null {
  if (!entry || !Array.isArray(entry.periods)) return null;
  return (
    entry.periods.find(
      (p) => p.start_date && p.end_date && p.start_date <= todayIso && todayIso <= p.end_date,
    ) ?? null
  );
}

function feeValueOf(raw: string | number | null | undefined): number | null {
  const text = moneyToString(raw);
  if (!text) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

/** Assemble one row, deriving both the display state and the table filter/sort fields. */
function makeFeeRow(
  typeCode: string,
  label: string,
  allowed: boolean,
  entry: MembershipFeeEntry | null,
  todayIso: string,
): MembershipFeeRow {
  const currentPeriod = currentPeriodOf(entry, todayIso);
  const statusKey: FeeStatusKey = entry === null ? 'missing' : currentPeriod ? 'current' : 'future';
  const registrationText = moneyToString(entry?.registration_fee);
  const currentFeeText = moneyToString(currentPeriod?.fee_per_period);
  return {
    typeCode,
    label,
    allowed,
    entry,
    currentPeriod,
    configured: entry !== null,
    registrationText,
    registrationValue: feeValueOf(registrationText),
    currentFeeText,
    currentFeeValue: feeValueOf(currentFeeText),
    currentRange: currentPeriod ? periodRange(currentPeriod) : '',
    currentStart: currentPeriod?.start_date ?? null,
    statusKey,
    statusRank: STATUS_RANK[statusKey],
  };
}

/** One row per membership type: the vocabulary ∪ catalog keys (catalog-only types surfaced too). */
export function buildFeeRows(
  fieldConfig: FieldConfig | null | undefined,
  catalog: MembershipFeesCatalog | null | undefined,
  lang: 'nl' | 'en' = 'nl',
  todayIso: string = new Date().toISOString().slice(0, 10),
): MembershipFeeRow[] {
  const fees = catalog?.fees ?? {};
  const rows = new Map<string, MembershipFeeRow>();
  for (const choice of membershipTypeChoices(fieldConfig, lang)) {
    rows.set(
      choice.value,
      makeFeeRow(choice.value, choice.label, choice.allowed, fees[choice.value] ?? null, todayIso),
    );
  }
  for (const code of Object.keys(fees)) {
    if (rows.has(code)) continue;
    rows.set(code, makeFeeRow(code, code, false, fees[code], todayIso));
  }
  return [...rows.values()].sort(
    (a, b) => a.label.localeCompare(b.label) || a.typeCode.localeCompare(b.typeCode),
  );
}

/** Normalize served money to a plain decimal string ("" when absent). */
export function moneyToString(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '';
  return typeof value === 'number' ? value.toFixed(2) : String(value).trim();
}

/** Periods in effective-date order (`start_date`). */
export function normalizePeriods(periods: MembershipFeePeriod[]): MembershipFeePeriod[] {
  return [...(periods ?? [])].sort((a, b) => a.start_date.localeCompare(b.start_date));
}

/** The day AFTER an ISO date ("" when unparseable) — the gap-free predecessor check. */
export function nextDay(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  if (!iso || Number.isNaN(d.getTime())) return '';
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

/**
 * The season default: the calendar year containing `todayIso` (design decision — "calendar-year
 * is the default period shape"). Used for the FIRST period of a type.
 */
export function defaultPeriod(
  todayIso: string = new Date().toISOString().slice(0, 10),
): MembershipFeePeriod {
  const year = todayIso.slice(0, 4) || String(new Date().getUTCFullYear());
  return {
    period: year,
    fee_per_period: '0.00',
    start_date: `${year}-01-01`,
    end_date: `${year}-12-31`,
    split_type: 'monthly',
  };
}

/**
 * The CONTIGUOUS next period after the last one — `start_date` = previous `end_date` + 1 day,
 * `end_date` = 31 Dec of that year (a mid-season split therefore stays inside the calendar-year
 * season, the default shape). It inherits the previous fee and split type, so raising a rate is
 * "Add period → change the amount". Seeding a same-year default instead would OVERLAP and the
 * contiguous/gap-free rule (client + SAM) rejects it.
 */
export function nextPeriodAfter(periods: MembershipFeePeriod[]): MembershipFeePeriod {
  const sorted = normalizePeriods(periods ?? []);
  const last = sorted[sorted.length - 1];
  const start = last?.end_date ? nextDay(last.end_date) : '';
  if (!start) return defaultPeriod();
  const year = start.slice(0, 4);
  return {
    // A year's first segment is labelled `2026`; a mid-season split gets `2026-07`.
    period: start.endsWith('-01-01') ? year : start.slice(0, 7),
    fee_per_period: moneyToString(last.fee_per_period) || '0.00',
    start_date: start,
    end_date: `${year}-12-31`,
    split_type: last.split_type === 'none' ? 'none' : 'monthly',
  };
}

export type PeriodProblemCode = 'order' | 'contiguity';

/** Period problems: an inverted range (`order`) or an overlap/gap (`contiguity`). */
export function periodProblems(
  periods: MembershipFeePeriod[],
): Array<{ index: number; code: PeriodProblemCode }> {
  const list = periods ?? [];
  const problems: Array<{ index: number; code: PeriodProblemCode }> = [];
  list.forEach((p, i) => {
    if (p.start_date && p.end_date && p.end_date < p.start_date) {
      problems.push({ index: i, code: 'order' });
    }
  });
  const sorted = normalizePeriods(list);
  for (let i = 1; i < sorted.length; i += 1) {
    const prev = sorted[i - 1];
    const cur = sorted[i];
    if (!prev.end_date || !cur.start_date) continue;
    if (cur.start_date !== nextDay(prev.end_date)) {
      problems.push({ index: list.indexOf(cur), code: 'contiguity' });
    }
  }
  return problems;
}

/**
 * The WHOLE-OBJECT write body: the existing catalog with ONE type's entry replaced (money as
 * decimal strings, periods normalized). A missing catalog seeds `EUR` / `HALF_UP`. Other types are
 * untouched — the write is whole-object, so a partial body would erase them.
 */
export function withFeeEntry(
  catalog: MembershipFeesCatalog | null | undefined,
  typeCode: string,
  entry: MembershipFeeEntry,
): MembershipFeesCatalog {
  const base: MembershipFeesCatalog =
    catalog && catalog.fees
      ? {
          currency: catalog.currency || 'EUR',
          rounding: catalog.rounding || 'HALF_UP',
          fees: { ...catalog.fees },
        }
      : { currency: 'EUR', rounding: 'HALF_UP', fees: {} };
  return {
    ...base,
    fees: {
      ...base.fees,
      [typeCode]: {
        registration_fee: moneyToString(entry.registration_fee),
        periods: normalizePeriods(entry.periods),
      },
    },
  };
}

/** Localized currency formatting; a missing amount renders as an em dash. */
export function formatMoney(
  value: string | number | null | undefined,
  currency: string,
  lang: 'nl' | 'en',
): string {
  const raw = moneyToString(value);
  if (raw === '') return '—';
  const numeric = Number(raw);
  if (!Number.isFinite(numeric)) return `${raw} ${currency}`.trim();
  try {
    return new Intl.NumberFormat(lang === 'nl' ? 'nl-NL' : 'en-GB', {
      style: 'currency',
      currency: currency || 'EUR',
    }).format(numeric);
  } catch {
    return `${raw} ${currency}`.trim();
  }
}

/** `2026-01-01 – 2026-12-31`. */
export function periodRange(p: MembershipFeePeriod): string {
  return `${p.start_date} – ${p.end_date}`;
}