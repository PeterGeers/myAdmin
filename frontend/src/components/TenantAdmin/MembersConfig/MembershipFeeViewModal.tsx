/**
 * Membership fee — READ-ONLY view modal (spec 50, R14; steering 32 modal pattern).
 *
 * The row-click target of the fee table ("view modal", like the Members view): it shows ONE
 * membership type's configured money — registration fee, status, and the effective-dated period
 * rows (period, fee per period, date range, split type). The footer offers Cancel(ghost)/Close and
 * an explicit **Edit** (orange) that hands control to `MembershipFeeEditModal` (read-only-first,
 * steering 32 §Modal Layout — the framed choice for this permission-sensitive record).
 */
import React from 'react';
import {
  Badge,
  Box,
  Button,
  Modal,
  ModalBody,
  ModalCloseButton,
  ModalContent,
  ModalFooter,
  ModalHeader,
  ModalOverlay,
  SimpleGrid,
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
import type { MembershipFeesCatalog } from '../../../types/members';
import type { MembershipFeeRow } from './membershipFeesModel';
import { formatMoney, periodRange } from './membershipFeesModel';

export interface MembershipFeeViewModalProps {
  isOpen: boolean;
  onClose: () => void;
  /** The row being viewed (null while closing). */
  row: MembershipFeeRow | null;
  /** The whole catalog (for `currency`). */
  catalog: MembershipFeesCatalog | null;
  lang: 'nl' | 'en';
  /** Explicit Edit — switches to the edit modal. */
  onEdit: () => void;
}

const Field: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <Box>
    <Text fontSize="xs" color="gray.400" mb={1}>
      {label}
    </Text>
    <Text fontSize="sm">{children}</Text>
  </Box>
);

export const MembershipFeeViewModal: React.FC<MembershipFeeViewModalProps> = ({
  isOpen,
  onClose,
  row,
  catalog,
  lang,
  onEdit,
}) => {
  const { t } = useTypedTranslation('admin');
  const currency = catalog?.currency || 'EUR';
  const entry = row?.entry ?? null;

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="lg" scrollBehavior="inside" isCentered>
      <ModalOverlay />
      <ModalContent bg="gray.800" color="white" data-testid="membership-fees-view-modal">
        <ModalHeader>
          {t('membersConfig.fees.view_title', { type: row?.label ?? '' })}
        </ModalHeader>
        <ModalCloseButton />
        <ModalBody>
          <SimpleGrid columns={{ base: 1, md: 2 }} spacing={4} mb={4}>
            <Field label={t('membersConfig.fees.registration_fee')}>
              {entry ? formatMoney(entry.registration_fee, currency, lang) : '—'}
            </Field>
            <Field label={t('membersConfig.fees.col_status')}>
              <Badge colorScheme={entry ? 'green' : 'gray'} data-testid="membership-fees-view-status">
                {entry
                  ? t('membersConfig.fees.status_configured')
                  : t('membersConfig.fees.status_missing')}
              </Badge>
            </Field>
          </SimpleGrid>

          <Text fontSize="xs" color="gray.400" mb={2}>
            {t('membersConfig.fees.periods')}
          </Text>
          {!entry || entry.periods.length === 0 ? (
            <Text fontSize="sm" color="gray.500" data-testid="membership-fees-view-no-periods">
              {t('membersConfig.fees.no_periods')}
            </Text>
          ) : (
            <TableContainer overflowX="auto">
              <Table variant="simple" size="sm" bg="gray.800">
                <Thead>
                  <Tr>
                    <Th color="gray.400">{t('membersConfig.fees.period_label')}</Th>
                    <Th color="gray.400" isNumeric>
                      {t('membersConfig.fees.fee_per_period')}
                    </Th>
                    <Th color="gray.400">{t('membersConfig.fees.start_date')}</Th>
                    <Th color="gray.400">{t('membersConfig.fees.end_date')}</Th>
                    <Th color="gray.400">{t('membersConfig.fees.split_type')}</Th>
                  </Tr>
                </Thead>
                <Tbody>
                  {entry.periods.map((p) => (
                    <Tr key={`${p.period}-${p.start_date}`}>
                      <Td>{p.period}</Td>
                      <Td isNumeric>{formatMoney(p.fee_per_period, currency, lang)}</Td>
                      <Td colSpan={2}>{periodRange(p)}</Td>
                      <Td>
                        {p.split_type === 'monthly'
                          ? t('membersConfig.fees.split_monthly')
                          : t('membersConfig.fees.split_none')}
                      </Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            </TableContainer>
          )}
        </ModalBody>
        <ModalFooter>
          <Button variant="ghost" mr={3} onClick={onClose}>
            {t('membersConfig.fees.close')}
          </Button>
          <Button colorScheme="orange" onClick={onEdit} data-testid="membership-fees-view-edit-btn">
            {t('membersConfig.fees.edit')}
          </Button>
        </ModalFooter>
      </ModalContent>
    </Modal>
  );
};

export default MembershipFeeViewModal;