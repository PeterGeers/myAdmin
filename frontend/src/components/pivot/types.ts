/**
 * Pivot value + filter types — the ONE home for the pivot value/filter union
 * (code-quality-fixes-2026-12-03 task 18). The pivot components and the
 * `usePivotConfig` hook import these instead of a per-file `any`, so a filter
 * value is type-checked from the editor through to the query.
 *
 * @module pivot/types
 */

/**
 * A pivot value: a result-cell value or a filter value.
 *
 * A filter is a scalar `string`, a comma-split `string[]` (multi-value IN
 * filter), or `null` (cleared); a result cell is a scalar. Kept a single union
 * so neither side falls back to `any`.
 */
export type PivotValue = string | number | boolean | string[] | null | undefined;

/** A per-column pivot filter map (column key → filter value). */
export type PivotFilters = Record<string, PivotValue>;
