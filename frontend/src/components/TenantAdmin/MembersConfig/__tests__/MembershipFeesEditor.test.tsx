/**
 * MembershipFeesEditor — the TenantAdmin fee surface (spec 50, R14; steering 32/33).
 *
 * Asserts the members-table-like flow: ONE ROW PER MEMBERSHIP TYPE, row click → read-only VIEW
 * modal, explicit Edit → EDIT modal, and Save writing the WHOLE catalog (other types preserved).
 * Services are mocked at the `membersApiService` edge; the real i18n renders the labels.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import React from 'react';
import { I18nextProvider } from 'react-i18next';
import { fireEvent, render, screen, waitFor } from '../../../../test-utils';
import i18n from '../../../../i18n';
import { MembershipFeesEditor } from '../MembershipFeesEditor';
import type { FieldConfig, MembershipFeesCatalog } from '../../../../types/members';

const mockGetFieldConfig = vi.fn();
const mockGetMembershipFees = vi.fn();
const mockWriteMembershipFees = vi.fn();

vi.mock('../../../../services/membersApiService', () => ({
  getFieldConfig: (...a: unknown[]) => mockGetFieldConfig(...a),
  getMembershipFees: (...a: unknown[]) => mockGetMembershipFees(...a),
  writeMembershipFees: (...a: unknown[]) => mockWriteMembershipFees(...a),
}));

const fieldConfig = {
  fields: [
    {
      key: 'membership_type',
      group: 'membership',
      type: 'enum',
      options: [
        { value: 'gewoon_lid', label: { nl: 'Gewoon lid', en: 'Standard' }, allowed: true, order: 10 },
        { value: 'erelid', label: { nl: 'Erelid', en: 'Honorary' }, allowed: false, order: 20 },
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
    erelid: { registration_fee: '0.00', periods: [] },
  },
};

function renderEditor() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MembershipFeesEditor />
    </I18nextProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  mockGetFieldConfig.mockResolvedValue(fieldConfig);
  mockGetMembershipFees.mockResolvedValue(catalog);
  mockWriteMembershipFees.mockResolvedValue({ success: true, configId: 'membership_fees', version: '7' });
});

describe('MembershipFeesEditor — one row per membership type', () => {
  it('renders a row for every type, configured or not', async () => {
    renderEditor();
    expect(await screen.findByTestId('membership-fees-row-gewoon_lid')).toBeInTheDocument();
    expect(screen.getByTestId('membership-fees-row-erelid')).toBeInTheDocument();
  });

  it('row click opens the READ-ONLY view modal (no edit form)', async () => {
    renderEditor();
    fireEvent.click(await screen.findByTestId('membership-fees-row-gewoon_lid'));
    expect(await screen.findByTestId('membership-fees-view-modal')).toBeInTheDocument();
    // The registration amount is shown, formatted for the locale.
    expect(screen.getAllByText(/12[.,]00/).length).toBeGreaterThan(0);
    expect(screen.queryByTestId('membership-fees-edit-modal')).not.toBeInTheDocument();
  });

  it('Edit in the view modal opens the edit modal, seeded with the entry', async () => {
    renderEditor();
    fireEvent.click(await screen.findByTestId('membership-fees-row-gewoon_lid'));
    fireEvent.click(await screen.findByTestId('membership-fees-view-edit-btn'));
    expect(await screen.findByTestId('membership-fees-edit-modal')).toBeInTheDocument();
    expect((screen.getByTestId('membership-fees-registration') as HTMLInputElement).value).toBe('12.00');
  });

  it('Save writes the WHOLE catalog with only this type replaced', async () => {
    renderEditor();
    fireEvent.click(await screen.findByTestId('membership-fees-row-gewoon_lid'));
    fireEvent.click(await screen.findByTestId('membership-fees-view-edit-btn'));
    const input = await screen.findByTestId('membership-fees-registration');
    fireEvent.change(input, { target: { value: '15.00' } });
    fireEvent.click(screen.getByTestId('membership-fees-save'));

    await waitFor(() => expect(mockWriteMembershipFees).toHaveBeenCalledTimes(1));
    const body = mockWriteMembershipFees.mock.calls[0][0] as MembershipFeesCatalog;
    expect(body.currency).toBe('EUR');
    expect(body.fees.gewoon_lid.registration_fee).toBe('15.00');
    // the sibling type is preserved — a partial body would erase it
    expect(body.fees.erelid).toEqual({ registration_fee: '0.00', periods: [] });
  });

  it('Add period appends a CONTIGUOUS next period (gap-free) and Save writes both', async () => {
    renderEditor();
    fireEvent.click(await screen.findByTestId('membership-fees-row-gewoon_lid'));
    fireEvent.click(await screen.findByTestId('membership-fees-view-edit-btn'));
    await screen.findByTestId('membership-fees-edit-modal');

    fireEvent.click(screen.getByTestId('membership-fees-add-period'));

    // The second row appears seeded AFTER the first (2026-12-31 → 2027-01-01), inheriting the fee,
    // so the form is valid immediately — a same-year default would overlap and block Save.
    await waitFor(() =>
      expect(screen.getByTestId('membership-fees-period-1')).toBeInTheDocument(),
    );
    expect((screen.getByTestId('membership-fees-start-1') as HTMLInputElement).value).toBe(
      '2027-01-01',
    );
    expect((screen.getByTestId('membership-fees-end-1') as HTMLInputElement).value).toBe(
      '2027-12-31',
    );
    expect((screen.getByTestId('membership-fees-fee-1') as HTMLInputElement).value).toBe('77.90');

    fireEvent.click(screen.getByTestId('membership-fees-save'));

    await waitFor(() => expect(mockWriteMembershipFees).toHaveBeenCalledTimes(1));
    const body = mockWriteMembershipFees.mock.calls[0][0] as MembershipFeesCatalog;
    expect(body.fees.gewoon_lid.periods.map((p) => p.start_date)).toEqual([
      '2026-01-01',
      '2027-01-01',
    ]);
    expect(body.fees.erelid).toEqual({ registration_fee: '0.00', periods: [] });
  });

  it('shows the Add period affordance + empty state for a type with no periods', async () => {
    renderEditor();
    fireEvent.click(await screen.findByTestId('membership-fees-row-erelid'));
    fireEvent.click(await screen.findByTestId('membership-fees-view-edit-btn'));
    await screen.findByTestId('membership-fees-edit-modal');

    // The affordance sits next to the "Periods" heading (above the table) with a helper line —
    // it must never be an easy-to-miss control below a scrolling table.
    expect(screen.getByTestId('membership-fees-add-period')).toBeInTheDocument();
    expect(screen.getByTestId('membership-fees-periods-hint')).toBeInTheDocument();
    expect(screen.getByTestId('membership-fees-periods-empty')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('membership-fees-add-period'));
    await waitFor(() =>
      expect(screen.getByTestId('membership-fees-period-0')).toBeInTheDocument(),
    );
    expect(screen.queryByTestId('membership-fees-periods-empty')).not.toBeInTheDocument();
  });

  it('every column offers a filter + sort (table framework), not just the type column', async () => {
    renderEditor();
    await screen.findByTestId('membership-fees-row-gewoon_lid');

    // one text filter per non-enum column + one enum select for the status column
    expect(screen.getByPlaceholderText('12.00')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('77.90')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('2026')).toBeInTheDocument();
    expect(screen.getByRole('combobox')).toBeInTheDocument();
    // five sortable headers: type, registration, current fee, period, status
    expect(screen.getAllByRole('button', { name: /^Sort by /i })).toHaveLength(5);
  });

  it('filters the money column on the currency-free amount', async () => {
    renderEditor();
    await screen.findByTestId('membership-fees-row-gewoon_lid');

    fireEvent.change(screen.getByPlaceholderText('12.00'), { target: { value: '12' } });

    await waitFor(() =>
      expect(screen.queryByTestId('membership-fees-row-erelid')).not.toBeInTheDocument(),
    );
    expect(screen.getByTestId('membership-fees-row-gewoon_lid')).toBeInTheDocument();
  });

  it('sorts by the current period fee numerically (rows without one sort last)', async () => {
    renderEditor();
    await screen.findByTestId('membership-fees-row-gewoon_lid');

    const [, , sortCurrentFee] = screen.getAllByRole('button', { name: /^Sort by /i });
    fireEvent.click(sortCurrentFee);

    await waitFor(() =>
      expect(
        screen
          .getAllByTestId(/^membership-fees-row-/)
          .map((el) => el.getAttribute('data-testid')),
      ).toEqual(['membership-fees-row-gewoon_lid', 'membership-fees-row-erelid']),
    );
  });

  it('filters the status column with the enum select', async () => {
    renderEditor();
    await screen.findByTestId('membership-fees-row-gewoon_lid');

    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'future' } });

    await waitFor(() =>
      expect(screen.queryByTestId('membership-fees-row-gewoon_lid')).not.toBeInTheDocument(),
    );
    expect(screen.getByTestId('membership-fees-row-erelid')).toBeInTheDocument();
  });

  it('flags a CONFIGURED type whose periods do not cover today (yellow, not green)', async () => {
    // The exact TEST confusion: the only period is 2027, so for today (2026) the fee/period columns
    // are empty — the status must say so instead of a misleading green "Configured".
    mockGetMembershipFees.mockResolvedValue({
      ...catalog,
      fees: {
        ...catalog.fees,
        gewoon_lid: {
          registration_fee: '12.00',
          periods: [
            {
              period: '2027',
              fee_per_period: '77.90',
              start_date: '2027-01-01',
              end_date: '2027-12-31',
              split_type: 'monthly',
            },
          ],
        },
      },
    });
    renderEditor();
    const badge = await screen.findByTestId('membership-fees-status-gewoon_lid');
    expect(badge).toHaveAttribute('data-state', 'future');
    // erelid has an entry with no periods → configured but never covering today
    expect(screen.getByTestId('membership-fees-status-erelid')).toHaveAttribute(
      'data-state',
      'future',
    );
  });

  it('every type is listed as not-configured when the catalog is empty', async () => {
    mockGetMembershipFees.mockResolvedValue({});
    renderEditor();
    expect(await screen.findByTestId('membership-fees-row-gewoon_lid')).toBeInTheDocument();
    expect(screen.getByTestId('membership-fees-row-erelid')).toBeInTheDocument();
  });
});