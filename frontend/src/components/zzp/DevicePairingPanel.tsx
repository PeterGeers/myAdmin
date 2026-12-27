/**
 * DevicePairingPanel (B2) — pair THIS device, and manage the tenant's paired devices.
 *
 * Opened from the Rittenregistratie tab. One active device per vehicle: pairing a vehicle
 * that is already paired replaces that device (the backend retires the old row), so the
 * panel names the device being replaced before it commits.
 *
 * Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-intake/design.md §4
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertDialog,
  AlertDialogBody,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogOverlay,
  Badge,
  Box,
  Button,
  FormControl,
  FormLabel,
  HStack,
  Input,
  Modal,
  ModalBody,
  ModalCloseButton,
  ModalContent,
  ModalFooter,
  ModalHeader,
  ModalOverlay,
  Select,
  Spinner,
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
  VStack,
  useToast,
} from '@chakra-ui/react';
import { useTypedTranslation } from '../../hooks/useTypedTranslation';
import type { Vehicle } from '../../types/zzpTrips';
import {
  clearStoredToken,
  getStoredToken,
  listDevices,
  pairOrReplaceDevice,
  revokeDevice,
  type DeviceTokenListItem,
} from '../../services/deviceTokenService';

export interface DevicePairingPanelProps {
  isOpen: boolean;
  onClose: () => void;
  vehicles: Vehicle[];
  /** Preselected vehicle from the page, if any. */
  defaultVehicleId?: number | null;
  /** Test seam: inject fake service calls. */
  service?: {
    list: typeof listDevices;
    pair: typeof pairOrReplaceDevice;
    revoke: typeof revokeDevice;
  };
}

const DEFAULT_LABEL = 'Mijn telefoon';
const STATE_COLOR = { active: 'green', expired: 'yellow', revoked: 'gray' } as const;

export function DevicePairingPanel({
  isOpen,
  onClose,
  vehicles,
  defaultVehicleId,
  service,
}: DevicePairingPanelProps) {
  const { t } = useTypedTranslation('zzp');
  const toast = useToast();
  // Memoised so `refresh` keeps a stable identity (the injected seam object would otherwise
  // be recreated every render and re-trigger the callback dependencies).
  const api = useMemo(
    () => service ?? { list: listDevices, pair: pairOrReplaceDevice, revoke: revokeDevice },
    [service],
  );

  const [label, setLabel] = useState(DEFAULT_LABEL);
  const [vehicleId, setVehicleId] = useState<number | ''>('');
  const [devices, setDevices] = useState<DeviceTokenListItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [storedId, setStoredId] = useState<number | null>(null);
  const [toRevoke, setToRevoke] = useState<DeviceTokenListItem | null>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setDevices(await api.list());
    } catch {
      toast({ title: t('devicePairing.loadError'), status: 'error', duration: 4000 });
    } finally {
      setLoading(false);
    }
  }, [api, t, toast]);

  useEffect(() => {
    if (!isOpen) return;
    const stored = getStoredToken();
    setStoredId(stored?.device_token_id ?? null);
    setLabel(stored?.label || DEFAULT_LABEL);
    setVehicleId(defaultVehicleId ?? stored?.vehicle_id ?? '');
    void refresh();
    // Only on open: re-running on refresh/t changes would reset the form while typing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  const activeForVehicle =
    vehicleId === ''
      ? undefined
      : devices.find((d) => d.vehicle_id === vehicleId && d.state === 'active');

  const reportError = (title: string, error: unknown): void => {
    toast({
      title,
      description: error instanceof Error ? error.message : undefined,
      status: 'error',
      duration: 6000,
    });
  };

  const handlePair = async (): Promise<void> => {
    if (vehicleId === '') return;
    if (activeForVehicle) {
      const ok = window.confirm(
        t('devicePairing.replaceConfirm', { label: activeForVehicle.label }) as string,
      );
      if (!ok) return;
    }
    setBusy(true);
    try {
      const stored = await api.pair(label.trim() || DEFAULT_LABEL, Number(vehicleId));
      setStoredId(stored.device_token_id);
      toast({ title: t('devicePairing.paired'), status: 'success', duration: 4000 });
      await refresh();
    } catch (error) {
      reportError(t('devicePairing.pairError'), error);
    } finally {
      setBusy(false);
    }
  };

  const handleUnpair = async (): Promise<void> => {
    if (storedId === null) return;
    setBusy(true);
    try {
      await api.revoke(storedId);
      clearStoredToken();
      setStoredId(null);
      toast({ title: t('devicePairing.unpaired'), status: 'info', duration: 4000 });
      await refresh();
    } catch (error) {
      reportError(t('devicePairing.revokeError'), error);
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async (): Promise<void> => {
    if (!toRevoke) return;
    const target = toRevoke;
    setToRevoke(null);
    setBusy(true);
    try {
      await api.revoke(target.id);
      if (target.id === storedId) {
        clearStoredToken();
        setStoredId(null);
      }
      toast({ title: t('devicePairing.revoked'), status: 'info', duration: 4000 });
      await refresh();
    } catch (error) {
      reportError(t('devicePairing.revokeError'), error);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Modal isOpen={isOpen} onClose={onClose} size="xl" isCentered>
        <ModalOverlay />
        <ModalContent bg="gray.800" color="white" borderWidth="1px" borderColor="gray.600">
          <ModalHeader color="orange.400">{t('devicePairing.title')}</ModalHeader>
          <ModalCloseButton />
          <ModalBody>
            <VStack align="stretch" spacing={4}>
              <Text fontSize="sm" color="gray.300">
                {t('devicePairing.intro')}
              </Text>

              <FormControl>
                {/* Dark surface + Chakra's light color mode: `theme.js` gives every Input/Select
                    `color: black` (baseStyle *and* the outline variant), so a field with a dark
                    `bg` and no text colour of its own renders black-on-black — exactly what
                    happened here. `sx` is applied last in Chakra's merge
                    (`assignAfter({}, __css, baseStyle, styleProps, sx)`), so the text colour
                    cannot be lost to the recipe (steering 32 §Theme & Colour). Chakra's FormLabel
                    recipe has no colour, so there a plain `color` prop is enough. */}
                <FormLabel fontSize="sm" color="gray.300">
                  {t('devicePairing.labelField')}
                </FormLabel>
                <Input
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  maxLength={100}
                  bg="gray.700"
                  borderColor="gray.600"
                  sx={{
                    color: 'white',
                    _placeholder: { color: 'gray.400' },
                    _hover: { borderColor: 'gray.500' },
                  }}
                  data-testid="device-label-input"
                />
              </FormControl>

              <FormControl isRequired>
                <FormLabel fontSize="sm" color="gray.300">
                  {t('devicePairing.vehicleField')}
                </FormLabel>
                <Select
                  placeholder={t('devicePairing.vehiclePlaceholder')}
                  value={vehicleId}
                  onChange={(e) => setVehicleId(e.target.value ? Number(e.target.value) : '')}
                  bg="gray.700"
                  borderColor="gray.600"
                  sx={{
                    color: 'white',
                    _hover: { borderColor: 'gray.500' },
                  }}
                  data-testid="device-vehicle-select"
                >
                  {vehicles.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.license_plate || '#' + v.id}
                    </option>
                  ))}
                </Select>
              </FormControl>

              {activeForVehicle && (
                <Box
                  borderWidth="1px"
                  borderColor="yellow.600"
                  borderRadius="md"
                  p={3}
                  bg="yellow.900"
                  color="yellow.100"
                  data-testid="device-replace-warning"
                >
                  {t('devicePairing.replaceWarning', {
                    label: activeForVehicle.label,
                    prefix: activeForVehicle.token_prefix,
                  })}
                </Box>
              )}

              <HStack>
                <Button
                  colorScheme="orange"
                  onClick={handlePair}
                  isLoading={busy}
                  isDisabled={vehicleId === ''}
                  data-testid="device-pair-button"
                >
                  {t('devicePairing.pairButton')}
                </Button>
                {storedId !== null && (
                  <Button
                    variant="outline"
                    onClick={handleUnpair}
                    isDisabled={busy}
                    sx={{ color: 'red.300' }}
                    data-testid="device-unpair-button"
                  >
                    {t('devicePairing.unpairButton')}
                  </Button>
                )}
              </HStack>

              <Box>
                <HStack justify="space-between" mb={2}>
                  <Text fontWeight="bold">{t('devicePairing.listTitle')}</Text>
                  {loading && <Spinner size="sm" color="orange.400" />}
                </HStack>
                {devices.length === 0 && !loading ? (
                  <Text fontSize="sm" color="gray.400" data-testid="device-list-empty">
                    {t('devicePairing.listEmpty')}
                  </Text>
                ) : (
                  <Table size="sm" data-testid="device-list">
                    <Thead>
                      <Tr>
                        <Th color="gray.400">{t('devicePairing.columnLabel')}</Th>
                        <Th color="gray.400">{t('devicePairing.columnVehicle')}</Th>
                        <Th color="gray.400">{t('devicePairing.columnState')}</Th>
                        <Th />
                      </Tr>
                    </Thead>
                    <Tbody>
                      {devices.map((d) => (
                        <Tr key={d.id} data-testid={'device-row-' + d.id}>
                          <Td>
                            <VStack align="start" spacing={0}>
                              <Text>{d.label}</Text>
                              <Text fontSize="xs" color="gray.400">
                                {d.token_prefix}
                              </Text>
                            </VStack>
                          </Td>
                          <Td>{d.vehicle_label || '#' + d.vehicle_id}</Td>
                          <Td>
                            <Badge colorScheme={STATE_COLOR[d.state]}>
                              {t('devicePairing.state.' + d.state)}
                            </Badge>
                          </Td>
                          <Td textAlign="right">
                            {d.state !== 'revoked' && (
                              <Button
                                size="xs"
                                variant="ghost"
                                sx={{ color: 'red.300' }}
                                onClick={() => setToRevoke(d)}
                                data-testid={'device-revoke-' + d.id}
                              >
                                {t('devicePairing.revokeButton')}
                              </Button>
                            )}
                          </Td>
                        </Tr>
                      ))}
                    </Tbody>
                  </Table>
                )}
              </Box>
            </VStack>
          </ModalBody>
          <ModalFooter>
            <Button variant="ghost" sx={{ color: 'white' }} onClick={onClose}>
              {t('common:buttons.close')}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      <AlertDialog
        isOpen={toRevoke !== null}
        leastDestructiveRef={cancelRef}
        onClose={() => setToRevoke(null)}
        isCentered
      >
        <AlertDialogOverlay>
          <AlertDialogContent bg="gray.800" color="white">
            <AlertDialogHeader color="orange.400">{t('devicePairing.revokeTitle')}</AlertDialogHeader>
            <AlertDialogBody color="gray.300">
              {t('devicePairing.revokeBody', { label: toRevoke?.label ?? '' })}
            </AlertDialogBody>
            <AlertDialogFooter>
              <Button
                ref={cancelRef}
                variant="ghost"
                sx={{ color: 'white' }}
                onClick={() => setToRevoke(null)}
              >
                {t('common:buttons.cancel')}
              </Button>
              <Button colorScheme="red" ml={3} onClick={handleRevoke} data-testid="device-revoke-confirm">
                {t('devicePairing.revokeButton')}
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialogOverlay>
      </AlertDialog>
    </>
  );
}

export default DevicePairingPanel;
