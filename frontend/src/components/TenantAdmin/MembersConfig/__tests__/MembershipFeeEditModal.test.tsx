/**
 * MembershipFeeEditModal — the money editor (spec 50, R14).
 *
 * Money is the highest-consequence surface in this module, so these pin BOTH halves:
 *  - the mirrored SAM rules (required/money/date format + contiguous, non-overlapping periods)
 *    block the save with the field error, and
 *  - a valid save writes the WHOLE catalog with only this type replaced (a partial body would
 *    erase every other type), money as decimal strings and periods normalized.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import React from 'react';
import { fireEvent, render, screen, waitFor } from '../../../../test-utils';
import i18n from '../../../../i18n';
import { MembershipFeeEditModal, initialFeeValues } from '../MembershipFeeEditModal';
import { buildFeeRows, defaultPeriod } from '../membershipFeesModel';
import type { MembershipFeeRow } from '../membershipFeesModel';
import { writeMembershipFees } from '../../../../services/membersApiService';
import type { FieldConfig, MembershipFeesCatalog } from '../../../../types/members';

vi.mock('../../../../services/membersApiService', () => ({ writeMembershipFees: vi.fn() }));

const { toastMock } = vi.hoisted(() => ({ toastMock: vi.fn() }));
vi.mock('@chakra-ui/react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@chakra-ui/react')>();
  return { ...actual, useToast: () => toastMock };
});
const mockWrite = vi.mocked(writeMembershipFees);

const fieldConfig = {
  fields: [
    {
      key: 'membership_type',
      options: [
        { value: 'standard', label: { nl: 'Standaard', en: 'Standard' }, order: 1 },
        { value: 'plus', label: { nl: 'Plus', en: 'Plus' }, order: 2 },
      ],
    },
  ],
} as unknown as FieldConfig;

const p2026 = {
  period: '2026',
  fee_per_period: '120.00',
  start_date: '2026-01-01',
  end_date: '2026-12-31',
  split_type: 'monthly' as const,
};
const p2027 = {
  period: '2027',
  fee_per_period: '120.00',
  start_date: '2027-01-01',
  end_date: '2027-12-31',
  split_type: 'monthly' as const,
};

const catalog: MembershipFeesCatalog = {
  currency: 'EUR',
  rounding: 'HALF_UP',
  fees: {
    standard: { registration_fee: '25.00', periods: [p2026] },
    plus: { registration_fee: '10.00', periods: [{ ...p2026 }] },
  },
};

const rows = buildFeeRows(fieldConfig, catalog, 'en', '2026-06-01');
const standardRow = rows.find((r) => r.typeCode === 'standard')!;
const plusRow = rows.find((r) => r.typeCode === 'plus')!;

const t = (key: string) => i18n.t(`admin:membersConfig.fees.${key}`);

const renderModal = (
  row: MembershipFeeRow | null = standardRow,
  cat: MembershipFeesCatalog | null = catalog,
) => {
  const onClose = vi.fn();
  const onSaved = vi.fn();
  render(
    <MembershipFeeEditModal isOpen onClose={onClose} row={row} catalog={cat} onSaved={onSaved} />,
  );
  return { onClose, onSaved };
};

beforeEach(() => {
  mockWrite.mockReset();
  toastMock.mockClear();
  mockWrite.mockResolvedValue(undefined as never);
});

describe('seeding', () => {
  it('seeds the configured entry: registration fee + its period rows', () => {
    renderModal();
    expect(screen.getByTestId('membership-fees-registration')).toHaveValue('25.00');
    expect(screen.getByTestId('membership-fees-period-0')).toHaveValue('2026');
    expect(screen.getByTestId('membership-fees-fee-0')).toHaveValue('120.00');
    expect(screen.getByTestId('membership-fees-start-0')).toHaveValue('2026-01-01');
    expect(screen.getByTestId('membership-fees-end-0')).toHaveValue('2026-12-31');
  });

  it('seeds ONE default calendar-year period for a not-yet-configured type', () => {
    const seeded = initialFeeValues(plusRow);
    expect(seeded.registration_fee).toBe('10.00');
    expect(seeded.periods).toHaveLength(1);

    // An entry that does not exist at all seeds "0.00" + the current calendar-year period.
    const unconfigured = initialFeeValues({ ...plusRow, entry: null });
    expect(unconfigured.registration_fee).toBe('0.00');
    expect(unconfigured.periods).toEqual([defaultPeriod()]);
  });

  it('keeps an existing entry with ZERO periods empty (no default is injected)', () => {
    const emptyCatalog: MembershipFeesCatalog = {
      ...catalog,
      fees: { ...catalog.fees, standard: { registration_fee: '25.00', periods: [] } },
    };
    const emptyRow = buildFeeRows(fieldConfig, emptyCatalog, 'en', '2026-06-01').find(
      (r) => r.typeCode === 'standard',
    )!;
    renderModal(emptyRow, emptyCatalog);
    expect(screen.getByTestId('membership-fees-periods-empty')).toBeInTheDocument();
  });

  it('adds a CONTIGUOUS next period (no overlap/gap by construction)', () => {
    renderModal();
    fireEvent.click(screen.getByTestId('membership-fees-add-period'));
    expect(screen.getByTestId('membership-fees-start-1')).toHaveValue('2027-01-01');
    expect(screen.getByTestId('membership-fees-end-1')).toHaveValue('2027-12-31');
    expect(screen.getByTestId('membership-fees-fee-1')).toHaveValue('120.00');
  });

  it('removes a period row', () => {
    renderModal();
    fireEvent.click(screen.getByTestId('membership-fees-remove-0'));
    expect(screen.getByTestId('membership-fees-periods-empty')).toBeInTheDocument();
  });
});

describe('validation mirrors the SAM rules (save blocked)', () => {
  it('rejects a non-money registration fee', async () => {
    renderModal();
    fireEvent.change(screen.getByTestId('membership-fees-registration'), {
      target: { value: 'abc' },
    });
    fireEvent.click(screen.getByTestId('membership-fees-save'));

    expect(await screen.findByText(t('err_money'))).toBeInTheDocument();
    expect(mockWrite).not.toHaveBeenCalled();
  });

  it('rejects a period fee with more than two decimals', async () => {
    renderModal();
    fireEvent.change(screen.getByTestId('membership-fees-fee-0'), {
      target: { value: '12.345' },
    });
    fireEvent.click(screen.getByTestId('membership-fees-save'));

    // Per-cell copy (task 21): the message is attached to the offending CELL, not just the form.
    expect(await screen.findByTestId('membership-fees-fee-error-0')).toHaveTextContent(
      t('err_money'),
    );
    expect(mockWrite).not.toHaveBeenCalled();
  });

  it('rejects a non-ISO date', async () => {
    renderModal();
    fireEvent.change(screen.getByTestId('membership-fees-start-0'), {
      target: { value: '01-01-2026' },
    });
    fireEvent.click(screen.getByTestId('membership-fees-save'));

    expect(await screen.findByTestId('membership-fees-start-error-0')).toHaveTextContent(
      t('err_date'),
    );
    expect(mockWrite).not.toHaveBeenCalled();
  });

  it('shows NO cell error for a valid row', () => {
    renderModal();
    expect(screen.queryByTestId('membership-fees-fee-error-0')).not.toBeInTheDocument();
    expect(screen.queryByTestId('membership-fees-start-error-0')).not.toBeInTheDocument();
  });

  it('rejects a gap between periods (contiguity)', async () => {
    renderModal();
    fireEvent.click(screen.getByTestId('membership-fees-add-period'));
    // Break the contiguous seam the add produced: start the second period a month later.
    fireEvent.change(screen.getByTestId('membership-fees-start-1'), {
      target: { value: '2027-02-01' },
    });
    fireEvent.click(screen.getByTestId('membership-fees-save'));

    expect(await screen.findByText(t('err_overlap'))).toBeInTheDocument();
    expect(mockWrite).not.toHaveBeenCalled();
  });
});

describe('submit payload (whole object, one entry replaced)', () => {
  it('writes the whole catalog: this type replaced, every other type untouched', async () => {
    const { onClose, onSaved } = renderModal();

    fireEvent.change(screen.getByTestId('membership-fees-registration'), {
      target: { value: '30.00' },
    });
    fireEvent.click(screen.getByTestId('membership-fees-add-period'));
    fireEvent.change(screen.getByTestId('membership-fees-split-1'), {
      target: { value: 'none' },
    });
    fireEvent.click(screen.getByTestId('membership-fees-save'));

    await waitFor(() => expect(mockWrite).toHaveBeenCalledTimes(1));
    expect(mockWrite).toHaveBeenCalledWith({
      currency: 'EUR',
      rounding: 'HALF_UP',
      fees: {
        standard: {
          registration_fee: '30.00',
          periods: [
            { ...p2026, fee_per_period: '120.00' },
            { ...p2027, split_type: 'none' },
          ],
        },
        plus: { registration_fee: '10.00', periods: [p2026] },
      },
    });

    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(toastMock).toHaveBeenCalledWith(
      expect.objectContaining({ title: t('saved'), status: 'success' }),
    );
  });

  it('keeps the save button blocked for a row-less modal (nothing to write)', async () => {
    renderModal(null);
    fireEvent.click(screen.getByTestId('membership-fees-save'));
    await waitFor(() => expect(screen.getByTestId('membership-fees-save')).toBeEnabled());
    expect(mockWrite).not.toHaveBeenCalled();
  });
});

describe('failure handling', () => {
  it('surfaces a save error and keeps the modal open (no onSaved/onClose)', async () => {
    mockWrite.mockRejectedValueOnce(new Error('validator said no') as never);
    const { onClose, onSaved } = renderModal();

    fireEvent.click(screen.getByTestId('membership-fees-save'));

    await waitFor(() =>
      expect(toastMock).toHaveBeenCalledWith(
        expect.objectContaining({ title: t('save_error'), status: 'error' }),
      ),
    );
    expect(onSaved).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.getByTestId('membership-fees-save')).toBeEnabled());
  });
});
