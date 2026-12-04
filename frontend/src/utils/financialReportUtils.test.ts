/**
 * Unit tests for the ONE money formatter (`formatAmount`).
 *
 * The 2026-12-03 code-quality pass collapsed seven local copies (budget grids, B&B matrix/charts,
 * duplicate dialog, check-reference + STR channel pages) onto this function. The tests pin BOTH the
 * historical output every call site relied on AND the two options that let the callers keep their
 * exact rendered strings while sharing one implementation:
 *  - `withCurrencySymbol: false` — budget grids print the € once in the column header;
 *  - `maxFractionDigits: 2` — the B&B matrix caps its cells at 2 decimals.
 */

import { formatAmount } from './financialReportUtils';

describe('formatAmount', () => {
  test('formats the default 2dec shape with the nl-NL separators and € prefix', () => {
    expect(formatAmount(1000)).toBe('€1.000,00');
    expect(formatAmount(1234.5)).toBe('€1.234,50');
    expect(formatAmount(0)).toBe('€0,00');
    expect(formatAmount(-99.99)).toBe('€-99,99');
  });

  test('keeps the historical fallback for NaN / undefined', () => {
    expect(formatAmount(Number.NaN)).toBe('€0,00');
    expect(formatAmount(undefined as unknown as number)).toBe('€0,00');
  });

  test('keeps up to 3 fraction digits by default (nl-NL cap for a 2-decimal minimum)', () => {
    expect(formatAmount(1234.567)).toBe('€1.234,567');
  });

  test('caps fraction digits when asked (the B&B matrix cell shape)', () => {
    expect(formatAmount(1234.567, '2dec', { maxFractionDigits: 2 })).toBe('€1.234,57');
    expect(formatAmount(1234.5, '2dec', { maxFractionDigits: 2 })).toBe('€1.234,50');
  });

  test('omits the currency symbol when asked (the budget-grid cell shape)', () => {
    expect(formatAmount(1234.5, '2dec', { withCurrencySymbol: false })).toBe('1.234,50');
    expect(formatAmount(0, '2dec', { withCurrencySymbol: false })).toBe('0,00');
  });

  test('supports the 0dec / k / m display formats', () => {
    expect(formatAmount(1234.567, '0dec')).toBe('€1.235');
    expect(formatAmount(1234.5, 'k')).toBe('€1.2K');
    expect(formatAmount(1_500_000, 'm')).toBe('€1.5M');
  });

  test('falls back to the 2dec shape for an unknown format', () => {
    expect(formatAmount(1234.5, 'nope')).toBe('€1.234,50');
  });
});
