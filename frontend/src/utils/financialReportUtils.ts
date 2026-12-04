/**
 * Shared utility functions for Balance and P&L report components.
 * Extracted from ActualsReport.tsx for reuse across both report pages.
 */

import { authenticatedPost } from '../services/apiService';
import type { PLRecord } from '../types/financialReports';

/** Options for {@link formatAmount}. The defaults reproduce the historical behaviour. */
export interface FormatAmountOptions {
  /**
   * Prefix the `€` symbol (default `true`). The budget grids render the symbol once in the column
   * header instead of on every cell, so they pass `false` — the VALUE is still formatted here.
   */
  withCurrencySymbol?: boolean;
  /**
   * Cap the fraction digits for the `2dec`/default formats (default: the nl-NL cap that follows
   * from a 2-decimal minimum, i.e. up to 3). `BnbYearMonthMatrix` pins `2` so its cells keep
   * exactly 2 decimals.
   */
  maxFractionDigits?: number;
}

/**
 * Format a numeric amount for display based on the selected format.
 * Uses the nl-NL locale with a € prefix. `format` defaults to 2dec (two decimals with
 * thousands separators), the shape the banking hook and most report call sites use, so this is
 * the ONE money formatter: `hooks/useBankingState` re-exports it instead of copying this case,
 * and the report / budget / B&B views import it instead of re-implementing a local copy.
 */
export function formatAmount(
  amount: number,
  format: string = '2dec',
  { withCurrencySymbol = true, maxFractionDigits }: FormatAmountOptions = {},
): string {
  const num = Number(amount) || 0;
  const symbol = withCurrencySymbol ? '€' : '';
  const decimals =
    maxFractionDigits === undefined
      ? { minimumFractionDigits: 2 }
      : { minimumFractionDigits: 2, maximumFractionDigits: maxFractionDigits };

  switch (format) {
    case '2dec':
      return `${symbol}${num.toLocaleString('nl-NL', decimals)}`;
    case '0dec':
      return `${symbol}${Math.round(num).toLocaleString('nl-NL')}`;
    case 'k':
      return `${symbol}${(num / 1000).toFixed(1)}K`;
    case 'm':
      return `${symbol}${(num / 1000000).toFixed(1)}M`;
    default:
      return `${symbol}${num.toLocaleString('nl-NL', decimals)}`;
  }
}

/**
 * Invalidate the backend MutatiesCache, then call the provided fetch function
 * to reload fresh data. Swallows invalidation errors (stale data is acceptable).
 */
export async function invalidateAndFetch(fetchFn: () => Promise<void>): Promise<void> {
  try {
    await authenticatedPost('/api/cache/invalidate', {});
  } catch (err) {
    console.warn('Cache invalidation failed, proceeding with fetch:', err);
  }
  await fetchFn();
}

/**
 * Generate column keys for the report table based on selected years and drill-down level.
 * Returns chronologically sorted keys.
 */
export function generateColumnKeys(
  years: string[],
  drillDownLevel: 'year' | 'quarter' | 'month'
): string[] {
  const sortedYears = [...years].sort((a, b) => parseInt(a) - parseInt(b));

  if (drillDownLevel === 'year') {
    return sortedYears;
  }

  if (drillDownLevel === 'quarter') {
    return sortedYears.flatMap(year =>
      ['Q1', 'Q2', 'Q3', 'Q4'].map(q => `${year}-${q}`)
    );
  }

  // month
  return sortedYears.flatMap(year =>
    ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
      .map(m => `${year}-${m}`)
  );
}

/**
 * Split P&L records into profit (revenue) and loss (cost) sets based on Parent prefix.
 * Revenue accounts start with profitPrefix (e.g. "8"), cost accounts start with lossPrefix (e.g. "4").
 * Records with other Parent prefixes are excluded from both sets.
 */
export function splitChartData(
  data: PLRecord[],
  profitPrefix: string,
  lossPrefix: string
): { profit: PLRecord[]; loss: PLRecord[] } {
  return {
    profit: data.filter(r => r.Parent.startsWith(profitPrefix)),
    loss: data.filter(r => r.Parent.startsWith(lossPrefix)),
  };
}
