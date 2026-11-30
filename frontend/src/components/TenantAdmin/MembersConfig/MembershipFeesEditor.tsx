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
  Th,
  Thead,
  Tr,
} from '@chakra-ui/react';
import { useTypedTranslation } from '../../../hooks/useTypedTranslation';
import { useFilterableTable } from '../../../hooks/useFilterableTable';
import { FilterableHeader } from '../../filters/FilterableHeader';
import { getFieldConfig, getMembershipFees } from '../../../services/membersApiService';
import type { FieldConfig, MembershipFeesCatalog } from '../../../types/members';
import type { MembershipFeeRow } from './membershipFeesModel';
import { buildFeeRows, formatMoney, periodRange } from './membershipFeesModel';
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
  const { filters, setFilter, sortField, sortDirection, handleSort, processedData } =
    useFilterableTable<FeeTableRow>(rows as FeeTableRow[], { initialFilters: { label: '' } });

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
                />
                <Th color="gray.400">{t('membersConfig.fees.col_registration')}</Th>
                <Th color="gray.400">{t('membersConfig.fees.col_current')}</Th>
                <Th color="gray.400">{t('membersConfig.fees.col_period')}</Th>
                <Th color="gray.400">{t('membersConfig.fees.col_status')}</Th>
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
                      {row.entry ? formatMoney(row.entry.registration_fee, currency, lang) : '—'}
                    </Text>
                  </Td>
                  <Td>
                    <Text fontSize="sm">
                      {row.currentPeriod
                        ? formatMoney(row.currentPeriod.fee_per_period, currency, lang)
                        : '—'}
                    </Text>
                  </Td>
                  <Td>
                    <Text fontSize="xs" color="gray.400">
                      {row.currentPeriod ? periodRange(row.currentPeriod) : '—'}
                    </Text>
                  </Td>
                  <Td>
                    <Badge
                      colorScheme={
                        !row.configured ? 'gray' : row.currentPeriod ? 'green' : 'yellow'
                      }
                      data-testid={`membership-fees-status-${row.typeCode}`}
                      data-state={
                        !row.configured ? 'missing' : row.currentPeriod ? 'current' : 'future'
                      }
                    >
                      {!row.configured
                        ? t('membersConfig.fees.status_missing')
                        : row.currentPeriod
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