/**
 * Sign-out scope dialog — "this device" vs "every device" vs cancel (R5.2–R5.5).
 *
 * Shared by both explicit sign-out entry points so a human never gets an unexplained instant
 * logout:
 *  - the user menu's Logout button, and
 *  - the idle warning banner's "sign out now" button.
 *
 * The *automatic* idle timeout does NOT use this dialog: at 0 s there is nobody to answer it, so the
 * guard signs out directly. Cancel semantics belong to the caller — the guard also re-arms the idle
 * timer, the menu simply closes.
 *
 * @module components/SignOutDialog
 */

import { useRef } from 'react';
import {
  AlertDialog,
  AlertDialogBody,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogOverlay,
  Button,
  HStack,
} from '@chakra-ui/react';
import { useTypedTranslation } from '../hooks/useTypedTranslation';

export interface SignOutDialogProps {
  isOpen: boolean;
  /** Cancel, Esc, or a click outside — performs neither sign-out. */
  onClose: () => void;
  /** Client_Sign_Out: end this browser's session only. */
  onSignOutHere: () => void;
  /** Global_Sign_Out: revoke the refresh token everywhere (lost-device escape hatch). */
  onLogoutEverywhere: () => void | Promise<void>;
  /** Extra test id so a caller's tests can target its own instance. */
  testId?: string;
}

export default function SignOutDialog({
  isOpen,
  onClose,
  onSignOutHere,
  onLogoutEverywhere,
  testId = 'sign-out-dialog',
}: SignOutDialogProps) {
  const { t } = useTypedTranslation('auth');
  const cancelRef = useRef<HTMLButtonElement>(null);

  return (
    <AlertDialog isOpen={isOpen} leastDestructiveRef={cancelRef} onClose={onClose} isCentered>
      <AlertDialogOverlay>
        <AlertDialogContent
          bg="gray.800"
          color="white"
          borderWidth="1px"
          borderColor="gray.600"
          borderRadius="md"
          maxH="90vh"
          overflowY="auto"
          data-testid={testId}
        >
          <AlertDialogHeader
            fontSize="lg"
            fontWeight="bold"
            color="orange.400"
            borderBottomWidth="1px"
            borderColor="gray.700"
          >
            {t('session.idle.logoutTitle')}
          </AlertDialogHeader>
          <AlertDialogBody color="gray.300">{t('session.idle.logoutBody')}</AlertDialogBody>
          <AlertDialogFooter borderTopWidth="1px" borderColor="gray.700">
            <HStack spacing={3}>
              {/* Chakra's `ghost` variant hard-codes `color: gray.800` in LIGHT color mode (this
                  theme sets no initialColorMode) → invisible on a gray.800 surface. `sx` is applied
                  after the variant, so it wins deterministically. */}
              <Button
                ref={cancelRef}
                onClick={onClose}
                size="md"
                minH="44px"
                variant="ghost"
                sx={{ color: 'white' }}
                _hover={{ bg: 'whiteAlpha.200' }}
                data-testid={`${testId}-cancel`}
              >
                {t('common:buttons.cancel')}
              </Button>
              <Button
                onClick={() => void onLogoutEverywhere()}
                size="md"
                minH="44px"
                variant="ghost"
                sx={{ color: 'red.300' }}
                _hover={{ bg: 'red.900' }}
                data-testid={`${testId}-everywhere`}
              >
                {t('session.idle.logoutEverywhere')}
              </Button>
              <Button
                onClick={onSignOutHere}
                size="md"
                minH="44px"
                colorScheme="orange"
                data-testid={`${testId}-here`}
              >
                {t('session.idle.logoutThisDevice')}
              </Button>
            </HStack>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialogOverlay>
    </AlertDialog>
  );
}