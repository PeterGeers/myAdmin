/**
 * `/zzp/device` — the paired phone's entry point (B4b).
 *
 * A **route shell**, not a second form: it decides which of three states applies and then renders
 * the existing Quick Trip component in device mode.
 *
 *   no token        → point at pairing *in the app* (never a code input — the phone cannot show one)
 *   token + 401     → the credential is gone: drop it and say so
 *   token           → `<DeviceModeProvider>` around `ZZPTripQuick`
 *
 * It sits outside `AuthProvider` (the `/apply` pattern), so there is no session here by
 * construction — which is exactly what "device mode" means.
 *
 * Reference: .kiro/specs/ZZP/rittenregistratie-device-edge/design.md §4, requirements R5
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Box, Button, Heading, Spinner, Text, VStack } from '@chakra-ui/react';
import { useTranslation } from 'react-i18next';
import { DeviceModeContext, type DeviceModeValue } from '../hooks/useDeviceMode';
import { useDeviceTripQueue } from '../hooks/useDeviceTripQueue';
import { clearStoredToken, getStoredToken } from '../services/deviceTokenService';
import {
  DeviceUnpairedError,
  createDeviceTrip,
  getDeviceContext,
  newClientUuid,
  type DeviceContext,
  type DeviceTripInput,
  type DeviceTripResult,
} from '../services/deviceTripService';
import ZZPTripQuick from './ZZPTripQuick';
type ShellState = 'checking' | 'unpaired' | 'ready' | 'error';

const ZZPDeviceTrips: React.FC = () => {
  const { t } = useTranslation('zzp');
  const [token, setToken] = useState<string | null>(null);
  const [context, setContext] = useState<DeviceContext | null>(null);
  const [state, setState] = useState<ShellState>('checking');

  /** The credential is gone (revoked/expired): forget it and say so. */
  const handleUnpaired = useCallback(() => {
    clearStoredToken();
    setToken(null);
    setContext(null);
    setState('unpaired');
  }, []);

  const loadContext = useCallback(async (activeToken: string) => {
    try {
      const fresh = await getDeviceContext(activeToken);
      setContext(fresh);
      setState('ready');
      return fresh;
    } catch (error) {
      if (error instanceof DeviceUnpairedError) {
        clearStoredToken();
        setToken(null);
        setContext(null);
        setState('unpaired');
        return null;
      }
      setState('error');
      return null;
    }
  }, []);

  useEffect(() => {
    const stored = getStoredToken();
    if (!stored?.token) {
      setState('unpaired');
      return;
    }
    setToken(stored.token);
    void loadContext(stored.token);
  }, [loadContext]);

  const queue = useDeviceTripQueue(token, handleUnpaired);

  const save = useCallback(
    async (input: Omit<DeviceTripInput, 'client_uuid'>): Promise<DeviceTripResult | null> => {
      if (!token) {
        handleUnpaired();
        return null;
      }
      const client_uuid = newClientUuid();
      try {
        const result = await createDeviceTrip(token, { ...input, client_uuid });
        // The next entry starts where this one ended.
        void loadContext(token);
        return result;
      } catch (error) {
        if (error instanceof DeviceUnpairedError) {
          handleUnpaired();
          throw error;
        }
        // Network failure: keep the entry — with THIS uuid — and let the queue retry it.
        queue.add({ ...input, client_uuid });
        return null;
      }
    },
    [token, queue, handleUnpaired, loadContext],
  );

  const refreshContext = useCallback(async () => {
    if (token) await loadContext(token);
  }, [token, loadContext]);

  // All hooks run before any early return. The value is stable per state change (token/context), so
  // the form's effects keyed on `device` re-run exactly when the prefill data actually changed —
  // e.g. right after a save — and it is `null` while a state is still incomplete.
  const value = useMemo<DeviceModeValue | null>(
    () => (token && context ? { token, context, queue, save, refreshContext } : null),
    [token, context, queue, save, refreshContext],
  );

  if (state === 'checking') {
    return (
      <Box minH="100vh" bg="gray.800" color="white" display="flex" alignItems="center" justifyContent="center">
        <VStack spacing={4}>
          <Spinner size="lg" color="orange.400" />
          <Text color="gray.400">{t('deviceTrips.checking')}</Text>
        </VStack>
      </Box>
    );
  }

  if (state === 'unpaired') {
    return (
      <Box minH="100vh" bg="gray.800" color="white" px={4} py={10} maxW="500px" mx="auto" data-testid="device-unpaired">
        <VStack spacing={4} align="stretch">
          <Heading size="md" color="orange.400">
            {t('deviceTrips.unpairedTitle')}
          </Heading>
          <Text color="gray.300">{t('deviceTrips.unpairedBody')}</Text>
          <Text fontSize="sm" color="gray.400">
            {t('deviceTrips.unpairedHint')}
          </Text>
          <Button colorScheme="orange" minH="44px" onClick={() => window.location.assign('/zzp/ritten/quick')}>
            {t('deviceTrips.openApp')}
          </Button>
        </VStack>
      </Box>
    );
  }

  if (state === 'error' || !context || !token) {
    return (
      <Box minH="100vh" bg="gray.800" color="white" px={4} py={10} maxW="500px" mx="auto" data-testid="device-error">
        <VStack spacing={4} align="stretch">
          <Heading size="md" color="orange.400">{t('deviceTrips.errorTitle')}</Heading>
          <Text color="gray.300">{t('deviceTrips.errorBody')}</Text>
          <Button
            colorScheme="orange"
            variant="outline"
            minH="44px"
            onClick={() => token && void loadContext(token)}
          >
            {t('deviceTrips.retry')}
          </Button>
        </VStack>
      </Box>
    );
  }

  if (!value) {
    // Unreachable in practice — the branches above cover every incomplete state — but the compiler
    // cannot know that, and a hook may not be called after an early return.
    return null;
  }

  return (
    <DeviceModeContext.Provider value={value}>
      <ZZPTripQuick />
    </DeviceModeContext.Provider>
  );
};

export default ZZPDeviceTrips;
