/**
 * The paired phone's non-form states (B4b) — `checking`, `unpaired`, `error`.
 *
 * Rendered **by the Quick Trip page itself** (`ZZPTripQuick`) while the device handshake is not
 * `ready`, so the phone needs no second page: one URL, one page, and the states are part of it.
 *
 * Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/requirements.md R5
 */

import React from 'react';
import { Box, Button, Heading, Spinner, Text, VStack } from '@chakra-ui/react';
import { useTranslation } from 'react-i18next';
import type { DeviceModeState } from '../../hooks/useDeviceMode';

interface DeviceTripGateProps {
  state: Exclude<DeviceModeState, 'ready'>;
  /** Re-run the handshake (network failure). */
  onRetry: () => void;
}

const STATE_TEST_ID: Record<Exclude<DeviceModeState, 'ready'>, string> = {
  checking: 'device-checking',
  unpaired: 'device-unpaired',
  error: 'device-error',
};

/**
 * Full-screen state card. `minH 44px` targets, same dark surface as the form (R5.8).
 */
const DeviceTripGate: React.FC<DeviceTripGateProps> = ({ state, onRetry }) => {
  const { t } = useTranslation('zzp');

  if (state === 'checking') {
    return (
      <Box
        minH="100vh"
        bg="gray.800"
        color="white"
        display="flex"
        alignItems="center"
        justifyContent="center"
        data-testid={STATE_TEST_ID.checking}
      >
        <VStack spacing={4}>
          <Spinner size="lg" color="orange.400" />
          <Text color="gray.400">{t('deviceTrips.checking')}</Text>
        </VStack>
      </Box>
    );
  }

  const isUnpaired = state === 'unpaired';
  return (
    <Box
      minH="100vh"
      bg="gray.800"
      color="white"
      px={4}
      py={10}
      maxW="500px"
      mx="auto"
      data-testid={STATE_TEST_ID[state]}
    >
      <VStack spacing={4} align="stretch">
        <Heading size="md" color="orange.400">
          {isUnpaired ? t('deviceTrips.unpairedTitle') : t('deviceTrips.errorTitle')}
        </Heading>
        <Text color="gray.300">
          {isUnpaired ? t('deviceTrips.unpairedBody') : t('deviceTrips.errorBody')}
        </Text>
        {isUnpaired ? (
          <>
            <Text fontSize="sm" color="gray.400">
              {t('deviceTrips.unpairedHint')}
            </Text>
            {/* The app itself (login → Rittenregistratie → Dit apparaat koppelen). */}
            <Button colorScheme="orange" minH="44px" onClick={() => window.location.assign('/')}>
              {t('deviceTrips.openApp')}
            </Button>
          </>
        ) : (
          <Button colorScheme="orange" variant="outline" minH="44px" onClick={onRetry}>
            {t('deviceTrips.retry')}
          </Button>
        )}
      </VStack>
    </Box>
  );
};

export default DeviceTripGate;
