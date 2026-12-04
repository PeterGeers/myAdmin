/**
 * PivotBuilderMeasures - unit tests (code-quality 2026-12-03 task 21).
 *
 * The component is the only editor for aggregate measures, and every edit must go back as ONE
 * merged measure at the RIGHT index (a wrong index silently rewrites a different measure).
 */

import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '../../test-utils';
import type { AggregateFunction, AggregateMeasure, ColumnDef } from '../../types/pivot';
import { PivotBuilderMeasures } from './PivotBuilderMeasures';
import { MAX_AGGREGATE_MEASURES } from './usePivotConfig';

const t = (key: string) => key;
const COLUMNS: ColumnDef[] = [{ name: 'Amount', type: 'decimal', label: 'Amount' }];
const FUNCTIONS: AggregateFunction[] = ['SUM', 'COUNT'];
const MEASURE: AggregateMeasure = { function: 'SUM', column: 'Amount' };

function renderMeasures(
  measures: AggregateMeasure[],
  overrides: Partial<React.ComponentProps<typeof PivotBuilderMeasures>> = {},
) {
  const onAdd = vi.fn();
  const onRemove = vi.fn();
  const onUpdate = vi.fn();
  render(
    <PivotBuilderMeasures
      measures={measures}
      aggregatableColumns={COLUMNS}
      aggregateFunctions={FUNCTIONS}
      onAdd={onAdd}
      onRemove={onRemove}
      onUpdate={onUpdate}
      t={t}
      {...overrides}
    />,
  );
  return { onAdd, onRemove, onUpdate };
}

describe('PivotBuilderMeasures', () => {
  it('renders the group label and one row per measure', () => {
    renderMeasures([MEASURE]);
    expect(screen.getByText('pivot.builder.aggregateMeasures')).toBeInTheDocument();
    // Two selects per measure: aggregate function + target column.
    expect(screen.getAllByRole('combobox')).toHaveLength(2);
    expect(screen.getByText('1/' + MAX_AGGREGATE_MEASURES)).toBeInTheDocument();
  });

  it('emits the merged measure at its own index when the function changes', () => {
    const { onUpdate } = renderMeasures([MEASURE, { function: 'AVG', column: 'Amount' }]);
    fireEvent.change(screen.getAllByRole('combobox')[2], { target: { value: 'COUNT' } });
    expect(onUpdate).toHaveBeenCalledWith(1, { function: 'COUNT', column: 'Amount' });
  });

  it('emits the merged measure at its own index when the column changes', () => {
    const { onUpdate } = renderMeasures([MEASURE]);
    fireEvent.change(screen.getAllByRole('combobox')[1], { target: { value: 'Amount' } });
    expect(onUpdate).toHaveBeenCalledWith(0, { function: 'SUM', column: 'Amount' });
  });

  it('removes the row at its own index', () => {
    const { onRemove } = renderMeasures([MEASURE]);
    fireEvent.click(screen.getByRole('button', { name: 'pivot.builder.removeMeasure' }));
    expect(onRemove).toHaveBeenCalledWith(0);
  });

  it('adds a measure through the add button', () => {
    const { onAdd } = renderMeasures([]);
    fireEvent.click(screen.getByText('pivot.builder.addMeasure'));
    expect(onAdd).toHaveBeenCalledTimes(1);
  });

  it('disables add at the cap and shows the counter', () => {
    const measures = Array.from({ length: MAX_AGGREGATE_MEASURES }, () => ({ ...MEASURE }));
    renderMeasures(measures);
    expect(screen.getByText('pivot.builder.addMeasure').closest('button')).toBeDisabled();
    expect(
      screen.getByText(`${MAX_AGGREGATE_MEASURES}/${MAX_AGGREGATE_MEASURES}`),
    ).toBeInTheDocument();
  });

  it('offers the * option only for COUNT (all rows)', () => {
    renderMeasures([{ function: 'COUNT', column: '*' }]);
    expect(screen.getByText('* (all rows)')).toBeInTheDocument();
  });
});
