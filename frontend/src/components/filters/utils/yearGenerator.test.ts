/**
 * Focused unit tests for the year-generation utility.
 *
 * Target: `components/filters/utils/yearGenerator.ts`. Covers the year-mode
 * generation branches (historical / future / combined / rolling + the
 * exhaustive default) and the small year helpers. Closes the Low-risk coverage
 * gap recorded in code-quality-fixes-2026-12-03 task 25.
 */
import { describe, it, expect } from 'vitest';
import type { YearGenerationConfig } from '../types';
import {
  generateYearOptions,
  getCurrentYear,
  isValidYear,
  parseYear,
  getYearRangeDescription,
} from './yearGenerator';

const CURRENT = new Date().getFullYear();

describe('generateYearOptions', () => {
  it('historical: parses, drops out-of-range/non-numeric, dedupes and sorts ascending', () => {
    expect(
      generateYearOptions({
        mode: 'historical',
        historicalYears: ['2023', '2021', '2022', '2023', '1899', '2201', 'abc'],
      }),
    ).toEqual(['2021', '2022', '2023']);
  });

  it('historical: empty or absent historicalYears yields []', () => {
    expect(generateYearOptions({ mode: 'historical', historicalYears: [] })).toEqual([]);
    expect(generateYearOptions({ mode: 'historical' })).toEqual([]);
  });

  it('future: current year + N future years', () => {
    expect(generateYearOptions({ mode: 'future', futureCount: 2 })).toEqual([
      String(CURRENT),
      String(CURRENT + 1),
      String(CURRENT + 2),
    ]);
  });

  it('future: a negative count is treated as 0 (current year only)', () => {
    expect(generateYearOptions({ mode: 'future', futureCount: -5 })).toEqual([
      String(CURRENT),
    ]);
  });

  it('combined: unions historical + current + future, deduped and sorted', () => {
    expect(
      generateYearOptions({
        mode: 'combined',
        historicalYears: ['2020', '2021'],
        futureCount: 1,
      }),
    ).toEqual(['2020', '2021', String(CURRENT), String(CURRENT + 1)].sort());
  });

  it('rolling: past + current + future window', () => {
    expect(
      generateYearOptions({ mode: 'rolling', pastCount: 2, futureCount: 1 }),
    ).toEqual([
      String(CURRENT - 2),
      String(CURRENT - 1),
      String(CURRENT),
      String(CURRENT + 1),
    ]);
  });

  it('throws on an unknown mode (exhaustive guard)', () => {
    expect(() =>
      generateYearOptions({ mode: 'nope' } as unknown as YearGenerationConfig),
    ).toThrow(/Unknown year generation mode/);
  });
});

describe('year helpers', () => {
  it('getCurrentYear returns the current year as a string', () => {
    expect(getCurrentYear()).toBe(String(CURRENT));
  });

  it('isValidYear accepts 1901–2199 and rejects everything else', () => {
    expect(isValidYear('2024')).toBe(true);
    expect(isValidYear('1899')).toBe(false);
    expect(isValidYear('2201')).toBe(false);
    expect(isValidYear('abc')).toBe(false);
  });

  it('parseYear normalizes string/number/Date and rejects invalid', () => {
    expect(parseYear('2024')).toBe('2024');
    expect(parseYear(2024)).toBe('2024');
    expect(parseYear(new Date(2024, 0, 1))).toBe('2024');
    expect(parseYear('nope')).toBeNull();
    expect(parseYear(1800)).toBeNull();
  });

  it('getYearRangeDescription summarizes a set', () => {
    expect(getYearRangeDescription([])).toBe('No years');
    expect(getYearRangeDescription(['2024'])).toBe('2024');
    expect(getYearRangeDescription(['2024', '2022', '2023'])).toBe('2022-2024');
  });
});
