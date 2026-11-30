/**
 * Membership fees editor — the TenantAdmin fee-authoring surface (spec 50, R14; steering 32).
 *
 * ONE ROW PER MEMBERSHIP TYPE (vocabulary ⊕ catalog) using the SAME table → view-modal →
 * edit-modal flow as the Members table: a row click opens the READ-ONLY view modal, whose explicit
 * Edit (or a direct edit) authors that type's money. The row set is the `membership_type` field's
 * inline `options` (R1) UNION the catalog keys, so a brand-new type shows as "not configured".
 * Loads the catalog once and refreshes after each save; the write is whole-object (server-validated).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Badge,
  Box,
  Heading,
  Spinner,
  Table,
  TableContainer,
  Tbody,
  Td,
  Text,
  Thead,
  Tr,
} from '@chakra-ui/react';
import { useTypedTranslation } from '../../../hooks/useTypedTranslation';
import { useFilterableTable } from '../../../hooks/useFilterableTable';
import { FilterableHeader } from '../../filters/FilterableHeader';
import { getFieldConfig, getMembershipFees } from '../../../services/membersApiService';
import type { FieldConfig, MembershipFeesCatalog } from '../../../types/members';
import type { MembershipFeeRow } from './membershipFeesModel';
import { buildFeeRows, formatMoney } from './membershipFeesModel';
import { MembershipFeeEditModal } from './MembershipFeeEditModal';
import { MembershipFeeViewModal } from './MembershipFeeViewModal';

type FeeTableRow = MembershipFeeRow & Record<string, unknown>;

export const MembershipFeesEditor: React.FC = () => {
  const { t, i18n } = useTypedTranslation('admin');
  const lang: 'nl' | 'en' = i18n.language?.startsWith('nl') ? 'nl' : 'en';

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [fieldConfig, setFieldConfig] = useState<FieldConfig | null>(null);
  const [catalog, setCatalog] = useState<MembershipFeesCatalog | null>(null);
  const [viewRow, setViewRow] = useState<MembershipFeeRow | null>(null);
  const [editRow, setEditRow] = useState<MembershipFeeRow | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [fc, fees] = await Promise.all([getFieldConfig<FieldConfig>(), getMembershipFees()]);
      setFieldConfig(fc);
      setCatalog(fees ?? null);
    } catch (err) {
      setError((err as { message?: string })?.message ?? t('membersConfig.fees.load_error'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const rows = useMemo(() => buildFeeRows(fieldConfig, catalog, lang), [fieldConfig, catalog, lang]);
  // EVERY column is filterable + sortable (steering 32 table framework). Money filters on the
  // currency-free decimal text and sorts on the numeric value; the period column filters on the
  // range text and sorts on the ISO start (chronological); status is an enum filter with a
  // semantic rank (current → planned-only → not configured).
  const { filters, setFilter, sortField, sortDirection, handleSort, processedData } =
    useFilterableTable<FeeTableRow>(rows as FeeTableRow[], {
      initialFilters: {
        label: '',
        registrationText: '',
        currentFeeText: '',
        currentRange: '',
        statusKey: '',
      },
      defaultSort: { field: 'label', direction: 'asc' },
    });

  const statusOptions = useMemo(
    () => [
      { value: 'current', label: t('membersConfig.fees.status_configured') },
      { value: 'future', label: t('membersConfig.fees.status_no_current') },
      { value: 'missing', label: t('membersConfig.fees.status_missing') },
    ],
    [t],
  );

  const currency = catalog?.currency || 'EUR';

  return (
    <Box data-testid="membership-fees-editor">
      <Heading size="sm" mb={1}>
        {t('membersConfig.fees.title')}
      </Heading>
      <Text fontSize="xs" color="gray.400" mb={4}>
        {t('membersConfig.fees.subtitle')}
      </Text>
      <Text fontSize="xs" color="gray.500" mb={3}>
        {t('membersConfig.fees.currency')}: {currency} · {t('membersConfig.fees.rounding')}:{' '}
        {catalog?.rounding || 'HALF_UP'}
      </Text>

      {loading ? (
        <Box py={8} textAlign="center">
          <Spinner data-testid="membership-fees-loading" color="orange.400" />
        </Box>
      ) : error ? (
        <Text fontSize="sm" color="red.300" data-testid="membership-fees-error">
          {error}
        </Text>
      ) : rows.length === 0 ? (
        <Text fontSize="sm" color="gray.500" data-testid="membership-fees-empty">
          {t('membersConfig.fees.empty')}
        </Text>
      ) : (
        <TableContainer overflowX="auto">
          <Table
            variant="simple"
            size="sm"
            bg="gray.800"
            aria-label={t('membersConfig.fees.title')}
          >
            <Thead>
              <Tr>
                <FilterableHeader
                  label={t('membersConfig.fees.col_type')}
                  filterValue={filters.label}
                  onFilterChange={(v) => setFilter('label', v)}
                  sortable
                  sortDirection={sortField === 'label' ? sortDirection : null}
                  onSort={() => handleSort('label')}
                  placeholder={t('membersConfig.fees.col_type')}
                  w="16rem"
                />
                <FilterableHeader
                  label={t('membersConfig.fees.col_registration')}
                  filterValue={filters.registrationText}
                  onFilterChange={(v) => setFilter('registrationText', v)}
                  sortable
                  sortDirection={sortField === 'registrationValue' ? sortDirection : null}
                  onSort={() => handleSort('registrationValue')}
                  placeholder="12.00"
                  isNumeric
                  w="10rem"
                />
                <FilterableHeader
                  label={t('membersConfig.fees.col_current')}
                  filterValue={filters.currentFeeText}
                  onFilterChange={(v) => setFilter('currentFeeText', v)}
                  sortable
                  sortDirection={sortField === 'currentFeeValue' ? sortDirection : null}
                  onSort={() => handleSort('currentFeeValue')}
                  placeholder="77.90"
                  isNumeric
                  w="11rem"
                />
                <FilterableHeader
                  label={t('membersConfig.fees.col_period')}
                  filterValue={filters.currentRange}
                  onFilterChange={(v) => setFilter('currentRange', v)}
                  sortable
                  sortDirection={sortField === 'currentStart' ? sortDirection : null}
                  onSort={() => handleSort('currentStart')}
                  placeholder="2026"
                  w="15rem"
                />
                <FilterableHeader
                  label={t('membersConfig.fees.col_status')}
                  filterValue={filters.statusKey}
                  onFilterChange={(v) => setFilter('statusKey', v)}
                  filterOptions={statusOptions}
                  sortable
                  sortDirection={sortField === 'statusRank' ? sortDirection : null}
                  onSort={() => handleSort('statusRank')}
                  w="13rem"
                />
              </Tr>
            </Thead>
            <Tbody>
              {processedData.map((row) => (
                <Tr
                  key={row.typeCode}
                  data-testid={`membership-fees-row-${row.typeCode}`}
                  cursor="pointer"
                  _hover={{ bg: 'gray.700' }}
                  role="button"
                  tabIndex={0}
                  aria-label={t('membersConfig.fees.view_title', { type: row.label })}
                  onClick={() => setViewRow(row)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      setViewRow(row);
                    }
                  }}
                >
                  <Td>
                    <Text fontSize="sm" color="gray.200">
                      {row.label}
                    </Text>
                  </Td>
                  <Td>
                    <Text fontSize="sm">
                      {row.registrationText ? formatMoney(row.registrationText, currency, lang) : '—'}
                    </Text>
                  </Td>
                  <Td>
                    <Text fontSize="sm">
                      {row.currentFeeText ? formatMoney(row.currentFeeText, currency, lang) : '—'}
                    </Text>
                  </Td>
                  <Td>
                    <Text fontSize="xs" color="gray.400">
                      {row.currentRange || '—'}
                    </Text>
                  </Td>
                  <Td>
                    <Badge
                      colorScheme={
                        row.statusKey === 'missing'
                          ? 'gray'
                          : row.statusKey === 'current'
                            ? 'green'
                            : 'yellow'
                      }
                      data-testid={`membership-fees-status-${row.typeCode}`}
                      data-state={row.statusKey}
                    >
                      {row.statusKey === 'missing'
                        ? t('membersConfig.fees.status_missing')
                        : row.statusKey === 'current'
                          ? t('membersConfig.fees.status_configured')
                          : t('membersConfig.fees.status_no_current')}
                    </Badge>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </TableContainer>
      )}

      <MembershipFeeViewModal
        isOpen={viewRow !== null}
        onClose={() => setViewRow(null)}
        row={viewRow}
        catalog={catalog}
        lang={lang}
        onEdit={() => {
          setEditRow(viewRow);
          setViewRow(null);
        }}
      />
      <MembershipFeeEditModal
        isOpen={editRow !== null}
        onClose={() => setEditRow(null)}
        row={editRow}
        catalog={catalog}
        onSaved={() => {
          void load();
        }}
      />
    </Box>
  );
};

export default MembershipFeesEditor;