/**
 * Membership fee — EDIT modal (spec 50, R14; steering 32 modal pattern).
 *
 * Authors ONE membership type's money with Formik + Yup: the registration fee and the
 * effective-dated period rows (period, fee per period, start/end date, split type). Save writes the
 * WHOLE catalog with only this type's entry replaced (`withFeeEntry`) through
 * `PUT /members/config/membership_fees` — the SAM validator is the authority on money/period rules
 * (non-overlapping, gap-free), which this form mirrors for UX. Cancel(ghost)/Save(orange),
 * `closeOnOverlayClick={false}`.
 */
import React, { useMemo } from 'react';
import {
  Button,
  FormControl,
  FormErrorMessage,
  FormLabel,
  HStack,
  IconButton,
  Input,
  Modal,
  ModalBody,
  ModalCloseButton,
  ModalContent,
  ModalFooter,
  ModalHeader,
  ModalOverlay,
  Select,
  Table,
  TableContainer,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
  useToast,
  VStack,
} from '@chakra-ui/react';
import { Field, FieldArray, Form, Formik } from 'formik';
import * as Yup from 'yup';
import { useTypedTranslation } from '../../../hooks/useTypedTranslation';
import { writeMembershipFees } from '../../../services/membersApiService';
import type { MembershipFeePeriod, MembershipFeesCatalog } from '../../../types/members';
import type { MembershipFeeRow } from './membershipFeesModel';
import { periodProblems, withFeeEntry } from './membershipFeesModel';
import { defaultPeriod, nextPeriodAfter } from './membershipFeesModel';

export interface MembershipFeeEditModalProps {
  isOpen: boolean;
  onClose: () => void;
  row: MembershipFeeRow | null;
  catalog: MembershipFeesCatalog | null;
  onSaved: () => void;
}

export interface FeeFormValues {
  registration_fee: string;
  periods: MembershipFeePeriod[];
}

const MONEY = /^\d+(\.\d{1,2})?$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Seed the form from the row's configured entry, or a sensible default when absent.
 *
 * An entry that EXISTS with `periods: []` keeps its empty list — "no periods" is a real state
 * (the derived fee is then None, R12.5); only a not-yet-configured type is seeded one period.
 */
export function initialFeeValues(row: MembershipFeeRow | null): FeeFormValues {
  const entry = row?.entry ?? null;
  return {
    registration_fee: entry ? String(entry.registration_fee) : '0.00',
    periods: entry ? entry.periods.map((p) => ({ ...p })) : [defaultPeriod()],
  };
}

/**
 * One table cell of a period row, carrying that field OWN validation message.
 *
 * The editor used to surface only the REGISTRATION-fee error and the array-level contiguity
 * message, so a bad period cell (money / date / required) blocked Save with NO visible feedback
 * at all. Each cell now wraps its input in a `FormControl`, so Chakra renders the message inline
 * (`isInvalid`) and wires `aria-invalid` / `aria-describedby` for assistive tech.
 */
const PeriodCell: React.FC<{ error?: string; testId: string; children: React.ReactNode }> = ({
  error,
  testId,
  children,
}) => (
  <Td>
    <FormControl isInvalid={Boolean(error)}>
      {children}
      {error ? <FormErrorMessage data-testid={testId}>{error}</FormErrorMessage> : null}
    </FormControl>
  </Td>
);

/**
 * Read one period cell Yup error (`errors.periods[index][field]`). The array-level contiguity
 * failure is a STRING on `errors.periods` rather than a per-row object, so it is skipped here.
 */
function periodCellError(
  periodsError: unknown,
  index: number,
  field: 'period' | 'fee_per_period' | 'start_date' | 'end_date',
): string | undefined {
  if (!Array.isArray(periodsError)) return undefined;
  const row = periodsError[index] as Record<string, unknown> | undefined;
  const message = row && typeof row === 'object' ? row[field] : undefined;
  return typeof message === 'string' ? message : undefined;
}

export const MembershipFeeEditModal: React.FC<MembershipFeeEditModalProps> = ({
  isOpen,
  onClose,
  row,
  catalog,
  onSaved,
}) => {
  const { t } = useTypedTranslation('admin');
  const toast = useToast();

  const schema = useMemo(() => {
    const money = Yup.string()
      .trim()
      .required(t('membersConfig.fees.err_required'))
      .matches(MONEY, t('membersConfig.fees.err_money'));
    const date = Yup.string()
      .trim()
      .required(t('membersConfig.fees.err_required'))
      .matches(ISO_DATE, t('membersConfig.fees.err_date'));
    return Yup.object({
      registration_fee: money,
      periods: Yup.array()
        .of(
          Yup.object({
            period: Yup.string().trim().required(t('membersConfig.fees.err_required')),
            fee_per_period: money,
            start_date: date,
            end_date: date,
            split_type: Yup.string().oneOf(['monthly', 'none']).required(),
          }),
        )
        .test('contiguity', t('membersConfig.fees.err_overlap'), (value) => {
          const periods = (value ?? []).filter(Boolean) as MembershipFeePeriod[];
          const inverted = periods.some(
            (p) => p.start_date && p.end_date && p.end_date < p.start_date,
          );
          return !inverted && periodProblems(periods).length === 0;
        }),
    });
  }, [t]);

  const handleSubmit = async (
    values: FeeFormValues,
    { setSubmitting }: { setSubmitting: (b: boolean) => void },
  ) => {
    if (!row) {
      setSubmitting(false);
      return;
    }
    const body = withFeeEntry(catalog, row.typeCode, {
      registration_fee: values.registration_fee,
      periods: values.periods,
    });
    try {
      await writeMembershipFees(body);
      toast({ title: t('membersConfig.fees.saved'), status: 'success' });
      onSaved();
      onClose();
    } catch (err) {
      toast({
        title: t('membersConfig.fees.save_error'),
        description: (err as { message?: string })?.message,
        status: 'error',
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="4xl"
      scrollBehavior="inside"
      closeOnOverlayClick={false}
      isCentered
    >
      <ModalOverlay />
      <ModalContent bg="gray.800" color="white" data-testid="membership-fees-edit-modal">
        <ModalHeader>
          {t('membersConfig.fees.edit_title', { type: row?.label ?? '' })}
        </ModalHeader>
        <ModalCloseButton />
        <Formik
          initialValues={initialFeeValues(row)}
          validationSchema={schema}
          onSubmit={handleSubmit}
          enableReinitialize
        >
          {({ isSubmitting, values, errors }) => (
            <Form>
              <ModalBody>
                <VStack align="stretch" spacing={4}>
                  <FormControl isInvalid={Boolean(errors.registration_fee)}>
                    <FormLabel fontSize="sm">
                      {t('membersConfig.fees.registration_fee')}
                    </FormLabel>
                    <Field
                      as={Input}
                      name="registration_fee"
                      size="sm"
                      data-testid="membership-fees-registration"
                    />
                    <FormErrorMessage>{String(errors.registration_fee ?? '')}</FormErrorMessage>
                  </FormControl>

                  <FieldArray name="periods">
                    {({ push, remove }) => (
                      <VStack align="stretch" spacing={2}>
                        <HStack justify="space-between" align="center">
                          <Text fontSize="xs" color="gray.400">
                            {t('membersConfig.fees.periods')}
                          </Text>
                          <Button
                            size="sm"
                            variant="outline"
                            colorScheme="orange"
                            type="button"
                            onClick={() => push(nextPeriodAfter(values.periods))}
                            data-testid="membership-fees-add-period"
                          >
                            + {t('membersConfig.fees.add_period')}
                          </Button>
                        </HStack>
                        <Text fontSize="xs" color="gray.500" data-testid="membership-fees-periods-hint">
                          {t('membersConfig.fees.periods_hint')}
                        </Text>
                        <TableContainer overflowX="auto">
                          <Table variant="simple" size="sm" bg="gray.800">
                            <Thead>
                              <Tr>
                                <Th color="gray.400" whiteSpace="nowrap">
                                  {t('membersConfig.fees.period_label')}
                                </Th>
                                <Th color="gray.400" whiteSpace="nowrap">
                                  {t('membersConfig.fees.fee_per_period')}
                                </Th>
                                <Th color="gray.400" whiteSpace="nowrap">
                                  {t('membersConfig.fees.start_date')}
                                </Th>
                                <Th color="gray.400" whiteSpace="nowrap">
                                  {t('membersConfig.fees.end_date')}
                                </Th>
                                <Th color="gray.400" whiteSpace="nowrap">
                                  {t('membersConfig.fees.split_type')}
                                </Th>
                                <Th />
                              </Tr>
                            </Thead>
                            <Tbody>
                              {values.periods.length === 0 && (
                                <Tr>
                                  <Td colSpan={6}>
                                    <Text
                                      fontSize="xs"
                                      color="gray.500"
                                      data-testid="membership-fees-periods-empty"
                                    >
                                      {t('membersConfig.fees.no_periods')}
                                    </Text>
                                  </Td>
                                </Tr>
                              )}
                              {values.periods.map((_p, index) => (
                                <Tr key={`period-${index}`}>
                                  <PeriodCell
                                    error={periodCellError(errors.periods, index, 'period')}
                                    testId={`membership-fees-period-error-${index}`}
                                  >
                                    <Field
                                      as={Input}
                                      name={`periods.${index}.period`}
                                      size="sm"
                                      w="7rem"
                                      data-testid={`membership-fees-period-${index}`}
                                    />
                                  </PeriodCell>
                                  <PeriodCell
                                    error={periodCellError(errors.periods, index, 'fee_per_period')}
                                    testId={`membership-fees-fee-error-${index}`}
                                  >
                                    <Field
                                      as={Input}
                                      name={`periods.${index}.fee_per_period`}
                                      size="sm"
                                      w="7rem"
                                      data-testid={`membership-fees-fee-${index}`}
                                    />
                                  </PeriodCell>
                                  <PeriodCell
                                    error={periodCellError(errors.periods, index, 'start_date')}
                                    testId={`membership-fees-start-error-${index}`}
                                  >
                                    <Field
                                      as={Input}
                                      name={`periods.${index}.start_date`}
                                      size="sm"
                                      w="9.5rem"
                                      placeholder="2026-01-01"
                                      data-testid={`membership-fees-start-${index}`}
                                    />
                                  </PeriodCell>
                                  <PeriodCell
                                    error={periodCellError(errors.periods, index, 'end_date')}
                                    testId={`membership-fees-end-error-${index}`}
                                  >
                                    <Field
                                      as={Input}
                                      name={`periods.${index}.end_date`}
                                      size="sm"
                                      w="9.5rem"
                                      placeholder="2026-12-31"
                                      data-testid={`membership-fees-end-${index}`}
                                    />
                                  </PeriodCell>
                                  <Td>
                                    <Field
                                      as={Select}
                                      name={`periods.${index}.split_type`}
                                      size="sm"
                                      w="10rem"
                                      bg="gray.700"
                                      color="white"
                                      data-testid={`membership-fees-split-${index}`}
                                    >
                                      <option value="monthly">
                                        {t('membersConfig.fees.split_monthly')}
                                      </option>
                                      <option value="none">
                                        {t('membersConfig.fees.split_none')}
                                      </option>
                                    </Field>
                                  </Td>
                                  <Td>
                                    <IconButton
                                      aria-label={t('membersConfig.fees.remove_period')}
                                      icon={<span aria-hidden>×</span>}
                                      size="xs"
                                      variant="ghost"
                                      color="whiteAlpha.800"
                                      _hover={{ bg: 'whiteAlpha.200' }}
                                      onClick={() => remove(index)}
                                      data-testid={`membership-fees-remove-${index}`}
                                    />
                                  </Td>
                                </Tr>
                              ))}
                            </Tbody>
                          </Table>
                        </TableContainer>
                        {typeof errors.periods === 'string' && (
                          <Text fontSize="xs" color="red.300">
                            {errors.periods}
                          </Text>
                        )}
                      </VStack>
                    )}
                  </FieldArray>
                </VStack>
              </ModalBody>
              <ModalFooter>
                <Button
                  colorScheme="orange"
                  type="submit"
                  isLoading={isSubmitting}
                  data-testid="membership-fees-save"
                >
                  {t('membersConfig.fees.save')}
                </Button>
              </ModalFooter>
            </Form>
          )}
        </Formik>
      </ModalContent>
    </Modal>
  );
};

export default MembershipFeeEditModal;