/**
 * Idle warning banner — non-blocking.
 *
 * Deliberately **not** a modal: the warning must never stop the user from working. Because the
 * banner leaves the page interactive, ordinary activity reaches the hook's document listeners and
 * closes it (that is the whole point of warn-then-logout). A modal `AlertDialog` was the first
 * implementation and it froze the page for the warn lead, making "activity resets the timer"
 * unreachable — see design §5 and R3/R8.
 *
 * @module components/IdleWarningBanner
 */

import { Box, Button, HStack, Text, VStack } from '@chakra-ui/react';
import { useEffect, useMemo, useState, type CSSProperties } from 'react';
import { useTypedTranslation } from '../hooks/useTypedTranslation';
import { formatRemaining, type SessionReason } from '../services/idleSession';

export interface IdleWarningBannerProps {
  open: boolean;
  reason: SessionReason;
  /** Absolute deadline; `null` while no warning is pending. */
  deadlineAt: number | null;
  onStay: () => void;
  onSignOutNow: () => void;
  /** Injected clock (R9.2). */
  now?: () => number;
}

const visuallyHidden: CSSProperties = {
  position: 'absolute',
  width: 1,
  height: 1,
  padding: 0,
  margin: -1,
  overflow: 'hidden',
  clip: 'rect(0 0 0 0)',
  whiteSpace: 'nowrap',
  border: 0,
};

export default function IdleWarningBanner({
  open,
  reason,
  deadlineAt,
  onStay,
  onSignOutNow,
  now,
}: IdleWarningBannerProps) {
  const { t } = useTypedTranslation('auth');
  const clock = useMemo(() => now ?? (() => Date.now()), [now]);
  const [remainingMs, setRemainingMs] = useState(0);

  useEffect(() => {
    if (!open || deadlineAt === null) return;
    const update = (): void => setRemainingMs(Math.max(0, deadlineAt - clock()));
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [open, deadlineAt, clock]);

  /** Escape = stay signed in, the same as the button (R3.3). */
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') onStay();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [open, onStay]);

  if (!open || deadlineAt === null) return null;

  const time = formatRemaining(remainingMs);
  // Announce whole minutes only — a per-second live region floods a screen reader (R8.2 / task 6.3).
  const minutesLeft = Math.floor(remainingMs / 60_000);
  const announcement =
    minutesLeft >= 1
      ? t('session.idle.minutesLeft', { count: minutesLeft })
      : remainingMs > 0
        ? t('session.idle.lessThanMinute')
        : '';

  // `data-idle-warning` marks this subtree for the idle hook, which ignores activity that originates
  // inside it — a button press here must reach its handler, not be read as "the user is still here".
  // `zIndex="overlay"` (1300) keeps the banner above page content but BELOW dialogs (`modal` 1400);
  // `toast` (1700) drew it on top of open dialogs and hid their action buttons on small screens.
  return (
    <Box
      position="fixed"
      bottom={{ base: 3, md: 6 }}
      left="50%"
      transform="translateX(-50%)"
      zIndex="overlay"
      w={{ base: 'calc(100vw - 1.5rem)', md: 'auto' }}
      maxW="560px"
      bg="gray.800"
      color="white"
      borderWidth="1px"
      borderColor="orange.500"
      borderRadius="md"
      boxShadow="lg"
      px={4}
      py={3}
      data-idle-warning
      data-testid="idle-warning-banner"
    >
      <VStack align="stretch" spacing={2}>
        <Text fontWeight="bold" color="orange.400">
          {t('session.idle.title')}
        </Text>
        <Text fontSize="sm" color="gray.300" data-testid="idle-countdown">
          {reason === 'ceiling'
            ? `${t('session.idle.ceilingBody')} ${time}`
            : t('session.idle.body', { time })}
        </Text>
        <HStack spacing={2} justify="flex-end" wrap="wrap">
          <Button
            onClick={onStay}
            size="md"
            minH="44px"
            colorScheme="orange"
            variant="solid"
          >
            {t('session.idle.stay')}
          </Button>
          <Button
            onClick={onSignOutNow}
            size="md"
            minH="44px"
            variant="ghost"
            sx={{ color: 'white' }}
            _hover={{ bg: 'whiteAlpha.200' }}
          >
            {t('session.idle.signOutNow')}
          </Button>
        </HStack>
        <span role="status" aria-live="polite" style={visuallyHidden}>
          {announcement}
        </span>
      </VStack>
    </Box>
  );
}