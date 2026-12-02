/**
 * MembershipFeeViewModal — the read-only fee view (spec 50, R14).
 *
 * The modal is the money-facing read surface of the fee table, so these pin: the CONFIGURED vs
 * MISSING state, the formatted registration fee and period rows (money via the shared
 * `formatMoney`, the range via `periodRange`), the "no periods" state (a real state, not an
 * error), and that Edit is an explicit hand-off (the record is permission-sensitive: view first).
 */
import { describe, expect, it, vi } from 'vitest';
import React from 'react';
import { fireEvent, render, screen } from '../../../../test-utils';
import i18n from '../../../../i18n';
import { MembershipFeeViewModal } from '../MembershipFeeViewModal';
import { buildFeeRows, formatMoney, periodRange } from '../membershipFeesModel';
import type { FieldConfig, MembershipFeesCatalog } from '../../../../types/members';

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

const period = {
  period: '2026',
  fee_per_period: '120.00',
  start_date: '2026-01-01',
  end_date: '2026-12-31',
  split_type: 'monthly' as const,
};

const catalog: MembershipFeesCatalog = {
  currency: 'EUR',
  rounding: 'HALF_UP',
  fees: { standard: { registration_fee: '25.00', periods: [period] } },
};

const TODAY = '2026-06-01';
const rows = buildFeeRows(fieldConfig, catalog, 'en', TODAY);
const configuredRow = rows.find((r) => r.typeCode === 'standard')!;
const missingRow = rows.find((r) => r.typeCode === 'plus')!;

const renderModal = (row = configuredRow, isOpen = true) => {
  const onClose = vi.fn();
  const onEdit = vi.fn();
  render(
    <MembershipFeeViewModal
      isOpen={isOpen}
      onClose={onClose}
      row={row}
      catalog={catalog}
      lang="en"
      onEdit={onEdit}
    />,
  );
  return { onClose, onEdit };
};

const t = (key: string) => i18n.t(`admin:membersConfig.fees.${key}`);

describe('MembershipFeeViewModal', () => {
  it('renders the configured money: registration fee, status and the period row', () => {
    renderModal();

    expect(screen.getByTestId('membership-fees-view-modal')).toBeInTheDocument();
    expect(screen.getByTestId('membership-fees-view-status')).toHaveTextContent(
      t('status_configured'),
    );
    expect(screen.getByText(formatMoney('25.00', 'EUR', 'en'))).toBeInTheDocument();

    expect(screen.getByText('2026')).toBeInTheDocument();
    expect(screen.getByText(formatMoney('120.00', 'EUR', 'en'))).toBeInTheDocument();
    expect(screen.getByText(periodRange(period))).toBeInTheDocument();
    expect(screen.getByText(t('split_monthly'))).toBeInTheDocument();
    expect(screen.queryByTestId('membership-fees-view-no-periods')).not.toBeInTheDocument();
  });

  it('renders the MISSING state for a type with no configured entry', () => {
    renderModal(missingRow);

    expect(screen.getByTestId('membership-fees-view-status')).toHaveTextContent(
      t('status_missing'),
    );
    expect(screen.getByText('—')).toBeInTheDocument();
    expect(screen.getByTestId('membership-fees-view-no-periods')).toBeInTheDocument();
  });

  it('treats an entry with zero periods as a real "no periods" state, not an error', () => {
    const emptyCatalog: MembershipFeesCatalog = {
      ...catalog,
      fees: { standard: { registration_fee: '25.00', periods: [] } },
    };
    const emptyRow = buildFeeRows(fieldConfig, emptyCatalog, 'en', TODAY).find(
      (r) => r.typeCode === 'standard',
    )!;

    const onClose = vi.fn();
    render(
      <MembershipFeeViewModal
        isOpen
        onClose={onClose}
        row={emptyRow}
        catalog={emptyCatalog}
        lang="en"
        onEdit={vi.fn()}
      />,
    );

    expect(screen.getByTestId('membership-fees-view-status')).toHaveTextContent(
      t('status_configured'),
    );
    expect(screen.getByTestId('membership-fees-view-no-periods')).toBeInTheDocument();
  });

  it('hands off to the editor only via the explicit Edit button', () => {
    const { onEdit, onClose } = renderModal();
    fireEvent.click(screen.getByTestId('membership-fees-view-edit-btn'));
    expect(onEdit).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('renders nothing while closed', () => {
    renderModal(configuredRow, false);
    expect(screen.queryByTestId('membership-fees-view-modal')).not.toBeInTheDocument();
  });
});
