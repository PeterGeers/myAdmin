/**
 * membershipFeesModel — PURE unit tests (spec 50, R14).
 *
 * One row per membership type (vocabulary ⊕ catalog), the CURRENT period, the whole-object write
 * merge (other types never lost), and the period contiguity/overlap rule the SAM validator enforces.
 */
import { describe, expect, it } from 'vitest';
import type { FieldConfig, MembershipFeesCatalog } from '../../../types/members';
import {
  buildFeeRows,
  currentPeriodOf,
  defaultPeriod,
  formatMoney,
  membershipTypeChoices,
  nextDay,
  nextPeriodAfter,
  periodProblems,
  withFeeEntry,
} from '../membershipFeesModel';

const fieldConfig = {
  fields: [
    {
      key: 'membership_type',
      group: 'membership',
      type: 'enum',
      options: [
        { value: 'erelid', label: { nl: 'Erelid', en: 'Honorary' }, allowed: false, order: 20 },
        { value: 'gewoon_lid', label: { nl: 'Gewoon lid', en: 'Standard' }, allowed: true, order: 10 },
      ],
    },
  ],
} as unknown as FieldConfig;

const catalog: MembershipFeesCatalog = {
  currency: 'EUR',
  rounding: 'HALF_UP',
  fees: {
    gewoon_lid: {
      registration_fee: '12.00',
      periods: [
        {
          period: '2026',
          fee_per_period: '77.90',
          start_date: '2026-01-01',
          end_date: '2026-12-31',
          split_type: 'monthly',
        },
      ],
    },
  },
};

describe('membershipTypeChoices', () => {
  it('reads the membership_type inline options in (order, value) order', () => {
    const choices = membershipTypeChoices(fieldConfig, 'nl');
    expect(choices.map((c) => c.value)).toEqual(['gewoon_lid', 'erelid']);
    expect(choices[0].label).toBe('Gewoon lid');
    expect(choices[1].allowed).toBe(false);
  });

  it('accepts a bare string option list', () => {
    const cfg = { fields: [{ key: 'membership_type', options: ['a', 'b'] }] } as unknown as FieldConfig;
    expect(membershipTypeChoices(cfg).map((c) => c.value)).toEqual(['a', 'b']);
  });

  it('returns [] when the field or config is absent', () => {
    expect(membershipTypeChoices(null)).toEqual([]);
    expect(membershipTypeChoices({ fields: [] } as unknown as FieldConfig)).toEqual([]);
  });
});

describe('currentPeriodOf', () => {
  it('finds the period containing today', () => {
    expect(currentPeriodOf(catalog.fees.gewoon_lid, '2026-06-15')?.period).toBe('2026');
  });

  it('returns null outside every period or for a missing entry', () => {
    expect(currentPeriodOf(catalog.fees.gewoon_lid, '2027-01-01')).toBeNull();
    expect(currentPeriodOf(null, '2026-06-15')).toBeNull();
  });
});

describe('buildFeeRows', () => {
  it('lists every membership type, configured or not, and catalog-only keys', () => {
    const withOrphan = {
      ...catalog,
      fees: {
        ...catalog.fees,
        sponsor: { registration_fee: '0.00', periods: [] },
      },
    };
    const rows = buildFeeRows(fieldConfig, withOrphan, 'nl', '2026-06-15');
    const byCode = new Map(rows.map((r) => [r.typeCode, r]));
    expect(byCode.get('gewoon_lid')?.configured).toBe(true);
    expect(byCode.get('gewoon_lid')?.currentPeriod?.fee_per_period).toBe('77.90');
    expect(byCode.get('erelid')?.configured).toBe(false);
    expect(byCode.get('erelid')?.currentPeriod).toBeNull();
    // catalog-only type is surfaced (fee authored before the vocabulary)
    expect(byCode.get('sponsor')?.configured).toBe(true);
  });
});

describe('withFeeEntry', () => {
  it('replaces ONE type and preserves every other type (whole-object write)', () => {
    const other = { registration_fee: '0.00', periods: [] };
    const seeded = { ...catalog, fees: { ...catalog.fees, erelid: other } };
    const body = withFeeEntry(seeded, 'gewoon_lid', {
      registration_fee: '15',
      periods: [
        {
          period: '2026',
          fee_per_period: '80',
          start_date: '2026-01-01',
          end_date: '2026-12-31',
          split_type: 'none',
        },
      ],
    });
    expect(body.fees.gewoon_lid.registration_fee).toBe('15');
    expect(body.fees.gewoon_lid.periods[0].fee_per_period).toBe('80');
    expect(body.fees.erelid).toEqual(other);
    expect(body.currency).toBe('EUR');
  });

  it('seeds EUR / HALF_UP when the catalog is absent', () => {
    const body = withFeeEntry(null, 'gewoon_lid', { registration_fee: '0', periods: [] });
    expect(body).toEqual({ currency: 'EUR', rounding: 'HALF_UP', fees: { gewoon_lid: { registration_fee: '0', periods: [] } } });
  });
});

describe('periodProblems / nextDay', () => {
  const p = (s: string, e: string) => ({
    period: s,
    fee_per_period: '1.00',
    start_date: s,
    end_date: e,
    split_type: 'monthly' as const,
  });

  it('accepts a gap-free, non-overlapping sequence', () => {
    expect(periodProblems([p('2026-01-01', '2026-12-31'), p('2027-01-01', '2027-12-31')])).toEqual([]);
  });

  it('flags an overlap/gap as contiguity', () => {
    expect(periodProblems([p('2026-01-01', '2026-12-31'), p('2027-02-01', '2027-12-31')])[0].code).toBe('contiguity');
    expect(periodProblems([p('2026-01-01', '2026-12-31'), p('2026-12-31', '2027-12-31')])[0].code).toBe('contiguity');
  });

  it('flags an inverted range as order', () => {
    const problems = periodProblems([p('2026-12-31', '2026-01-01')]);
    expect(problems.some((x) => x.code === 'order')).toBe(true);
  });

  it('nextDay rolls over month/year boundaries', () => {
    expect(nextDay('2026-12-31')).toBe('2027-01-01');
    expect(nextDay('2026-02-28')).toBe('2026-03-01');
    expect(nextDay('')).toBe('');
  });
});

describe('buildFeeRows — filter/sort fields', () => {
  it('derives the currency-free text, numeric value, range and status for each row', () => {
    const rows = buildFeeRows(fieldConfig, catalog, 'nl', '2026-06-15');
    const configured = rows.find((r) => r.typeCode === 'gewoon_lid')!;
    expect(configured.registrationText).toBe('12.00');
    expect(configured.registrationValue).toBe(12);
    expect(configured.currentFeeText).toBe('77.90');
    expect(configured.currentFeeValue).toBe(77.9);
    expect(configured.currentRange).toBe('2026-01-01 – 2026-12-31');
    expect(configured.currentStart).toBe('2026-01-01');
    expect(configured.statusKey).toBe('current');
    expect(configured.statusRank).toBe(0);
  });

  it('a not-configured type has empty sort fields and ranks last', () => {
    const rows = buildFeeRows(fieldConfig, catalog, 'nl', '2026-06-15');
    const missing = rows.find((r) => r.typeCode === 'erelid')!;
    expect(missing.statusKey).toBe('missing');
    expect(missing.statusRank).toBe(2);
    expect(missing.registrationText).toBe('');
    expect(missing.registrationValue).toBeNull();
    expect(missing.currentFeeText).toBe('');
    expect(missing.currentFeeValue).toBeNull();
    expect(missing.currentRange).toBe('');
    expect(missing.currentStart).toBeNull();
  });

  it('a configured type whose only period is in the future is "future" (rank 1)', () => {
    const futureCatalog = {
      currency: 'EUR',
      rounding: 'HALF_UP' as const,
      fees: {
        gewoon_lid: {
          registration_fee: '12.00',
          periods: [
            {
              period: '2027',
              fee_per_period: '77.90',
              start_date: '2027-01-01',
              end_date: '2027-12-31',
              split_type: 'monthly' as const,
            },
          ],
        },
      },
    };
    const rows = buildFeeRows(fieldConfig, futureCatalog, 'nl', '2026-06-15');
    const row = rows.find((r) => r.typeCode === 'gewoon_lid')!;
    expect(row.statusKey).toBe('future');
    expect(row.statusRank).toBe(1);
    expect(row.registrationValue).toBe(12);
    expect(row.currentFeeValue).toBeNull();
  });
});

describe('formatMoney', () => {
  it('formats a decimal string and dashes an absent amount', () => {
    expect(formatMoney('77.9', 'EUR', 'en')).toMatch(/77\.90/);
    expect(formatMoney(null, 'EUR', 'en')).toBe('—');
  });
});

describe('defaultPeriod / nextPeriodAfter', () => {
  it('seeds the calendar-year season for a first period', () => {
    expect(defaultPeriod('2026-06-15')).toEqual({
      period: '2026',
      fee_per_period: '0.00',
      start_date: '2026-01-01',
      end_date: '2026-12-31',
      split_type: 'monthly',
    });
  });

  it('appends a CONTIGUOUS next year and inherits fee + split', () => {
    const last = {
      period: '2026',
      fee_per_period: '77.90',
      start_date: '2026-01-01',
      end_date: '2026-12-31',
      split_type: 'monthly' as const,
    };
    const next = nextPeriodAfter([last]);
    expect(next.start_date).toBe('2027-01-01');
    expect(next.end_date).toBe('2027-12-31');
    expect(next.period).toBe('2027');
    expect(next.fee_per_period).toBe('77.90');
    expect(next.split_type).toBe('monthly');
    // the whole point: the appended period is VALID (gap-free) against the existing one
    expect(periodProblems([last, next])).toEqual([]);
  });

  it('splits mid-season: starts the day after the previous end, ends at the season boundary', () => {
    const first = {
      period: '2026',
      fee_per_period: '77.90',
      start_date: '2026-01-01',
      end_date: '2026-06-30',
      split_type: 'none' as const,
    };
    const next = nextPeriodAfter([first]);
    expect(next.start_date).toBe('2026-07-01');
    expect(next.end_date).toBe('2026-12-31');
    expect(next.period).toBe('2026-07');
    expect(next.split_type).toBe('none');
    expect(periodProblems([first, next])).toEqual([]);
  });

  it('falls back to the calendar-year default with no usable predecessor', () => {
    expect(nextPeriodAfter([]).period).toBe(String(new Date().getUTCFullYear()));
    expect(
      nextPeriodAfter([{ period: 'x', fee_per_period: '1.00', start_date: '2026-01-01', end_date: '' }]),
    ).toBeTruthy();
  });

  it('does not double-count an unsorted list (last = highest end_date)', () => {
    const a = { period: '2027', fee_per_period: '80.00', start_date: '2027-01-01', end_date: '2027-12-31', split_type: 'monthly' as const };
    const b = { period: '2026', fee_per_period: '77.90', start_date: '2026-01-01', end_date: '2026-12-31', split_type: 'monthly' as const };
    expect(nextPeriodAfter([a, b]).start_date).toBe('2028-01-01');
  });
});