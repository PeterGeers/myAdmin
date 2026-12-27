// mobile-exempt: form-only page, responsive by construction (Container maxW="md" + px={4}; full-width buttons) — no wide element to wrap.
/**
 * Login Page Component
 *
 * Passwordless sign-in (AWS Cognito). Controls:
 *   - "Sign in with a passkey" (primary; task 2.6)
 *   - "Email me a code" — passwordless email OTP; offers passkey creation right
 *     after the code (tasks 5.1/5.2)
 * The email/password fallback was retired (task 2.7 / D0.5).
 * (spec Common/cognito-token-hardening)
 */

import React, { useState } from 'react';
import {
  Box,
  VStack,
  Heading,
  Button,
  Image,
  Text,
  useToast,
  Container,
  HStack,
  Link,
  Checkbox,
  Input,
  FormControl,
  FormLabel,
} from '@chakra-ui/react';
import { useTranslation } from 'react-i18next';
import { LockIcon } from '@chakra-ui/icons';
import {
  signInWithPasskey,
  isPasskeySupported,
  signInWithEmailCode,
  confirmEmailCode,
  registerPasskey,
} from '../services/authService';
import EnvironmentIndicator from '../components/EnvironmentIndicator';
import { isSharedDevice, setSharedDevice } from '../config/sharedDevice';

interface LoginProps {
  onLoginSuccess?: () => void;
}

export default function Login({ onLoginSuccess }: LoginProps) {
  const { t } = useTranslation();
  const toast = useToast();

  const [email, setEmail] = useState('');
  const [isPasskeyLoading, setIsPasskeyLoading] = useState(false);

  // Email-code (passwordless) flow state — spec tasks 5.1/5.2.
  const [emailCode, setEmailCode] = useState('');
  const [isEmailCodeLoading, setIsEmailCodeLoading] = useState(false);
  const [isPasskeyOfferLoading, setIsPasskeyOfferLoading] = useState(false);

  // Shared-device mode (task 4.1) — per-tab; when set, tokens go to sessionStorage.
  const [sharedDevice, setSharedDeviceChecked] = useState(isSharedDevice());

  type ViewType = 'login' | 'emailCode' | 'offerPasskey';
  const [view, setView] = useState<ViewType>('login');

  const isLoading = isPasskeyLoading || isEmailCodeLoading;

  /**
   * Handle passkey (WebAuthn) sign-in.
   */
  const handlePasskeyLogin = async () => {
    if (!email) {
      toast({
        title: t('auth:login.loginFailed'),
        description: t('auth:login.emailLabel') + ' is required.',
        status: 'warning',
        duration: 3000,
        isClosable: true,
      });
      return;
    }

    try {
      setIsPasskeyLoading(true);
      const result = await signInWithPasskey(email);

      if (result.isSignedIn) {
        onLoginSuccess?.();
      }
    } catch (error: unknown) {
      const errorName = (error instanceof Error && 'name' in error) ? error.name : '';
      const errorMessage = error instanceof Error ? error.message : '';
      let description = t('auth:login.passkeyFailed');

      if (errorName === 'NotAuthorizedException') {
        description = t('auth:login.noPasskeyRegistered');
      } else if (errorMessage.includes('cancelled') || errorMessage.includes('AbortError')) {
        description = t('auth:login.passkeyCancelled');
      }

      toast({
        title: t('auth:login.loginFailed'),
        description,
        status: 'error',
        duration: 5000,
        isClosable: true,
      });
    } finally {
      setIsPasskeyLoading(false);
    }
  };

  /**
   * Start passwordless sign-in — Cognito emails a one-time code (tasks 5.1/5.2).
   */
  const handleEmailCodeLogin = async () => {
    if (!email) {
      toast({ title: t('auth:login.emailLabel') + ' is required.', status: 'warning', duration: 3000 });
      return;
    }
    try {
      setIsEmailCodeLoading(true);
      await signInWithEmailCode(email);
      toast({ title: t('auth:login.emailCodeSent'), status: 'success', duration: 5000, isClosable: true });
      setEmailCode('');
      setView('emailCode');
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : '';
      toast({ title: t('auth:login.emailCodeSendFailed'), description: message, status: 'error', duration: 5000, isClosable: true });
    } finally {
      setIsEmailCodeLoading(false);
    }
  };

  /**
   * Verify the emailed one-time code; on success offer passkey creation (task 5.2).
   */
  const handleConfirmEmailCode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!emailCode) return;
    try {
      setIsEmailCodeLoading(true);
      const result = await confirmEmailCode(emailCode);
      if (result.isSignedIn) {
        setEmailCode('');
        // Offer passkey creation right after a code sign-in (D0.5 / task 5.2) — only
        // when the browser supports passkeys; otherwise finish the login.
        if (isPasskeySupported()) {
          setView('offerPasskey');
        } else {
          onLoginSuccess?.();
        }
      }
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : '';
      toast({ title: t('auth:login.emailCodeFailed'), description: message, status: 'error', duration: 5000, isClosable: true });
    } finally {
      setIsEmailCodeLoading(false);
    }
  };

  /**
   * Create a passkey for this device, offered right after the email-code sign-in.
   * A failure is non-fatal — the user is already signed in.
   */
  const handleOfferPasskey = async () => {
    try {
      setIsPasskeyOfferLoading(true);
      await registerPasskey();
      toast({ title: t('auth:login.passkeyCreated'), status: 'success', duration: 3000, isClosable: true });
      onLoginSuccess?.();
    } catch {
      toast({ title: t('auth:login.passkeyCreateFailed'), status: 'warning', duration: 5000, isClosable: true });
      onLoginSuccess?.();
    } finally {
      setIsPasskeyOfferLoading(false);
    }
  };

  const handleSkipPasskeyOffer = () => {
    onLoginSuccess?.();
  };

  /** Toggle shared-device mode for this tab (task 4.1). */
  const handleSharedDeviceChange = (enabled: boolean) => {
    setSharedDeviceChecked(enabled);
    setSharedDevice(enabled);
  };

  // Shared wrapper for all views
  const renderWrapper = (children: React.ReactNode) => (
    <Box minH="100vh" bg="gray.900" display="flex" alignItems="center" justifyContent="center" px={4}>
      <Container maxW="md">
        <VStack spacing={8} bg="gray.800" p={8} borderRadius="lg" boxShadow="2xl">
          <Image src={`${import.meta.env.BASE_URL}/jabaki-logo.png`} alt="myAdmin Logo" maxW="200px" mb={4} />
          {/* Env 5.1 — show the active environment (TEST/PROD) on the login screen. */}
          <EnvironmentIndicator variant="compact" />
          {children}
          <Text color="gray.500" fontSize="xs" textAlign="center">{t('auth:login.protectedBy')}</Text>
        </VStack>
      </Container>
    </Box>
  );

  // Email-code view — enter the one-time code Cognito emailed (tasks 5.1/5.2)
  if (view === 'emailCode') {
    return renderWrapper(
      <>
        <VStack spacing={2}>
          <Heading color="orange.400" size="lg">{t('auth:login.emailCodeTitle')}</Heading>
          <Text color="gray.300" fontSize="sm" textAlign="center">{t('auth:login.emailCodeSubtitle')}</Text>
        </VStack>
        <Box as="form" w="full" onSubmit={handleConfirmEmailCode}>
          <VStack spacing={4}>
            <FormControl isRequired>
              <FormLabel color="gray.300">{t('auth:login.emailCodeLabel')}</FormLabel>
              <Input value={emailCode} onChange={(e) => setEmailCode(e.target.value)} placeholder="123456"
                inputMode="numeric" autoComplete="one-time-code"
                bg="gray.700" color="white" borderColor="gray.600" _hover={{ borderColor: 'gray.500' }}
                _focus={{ borderColor: 'orange.400', boxShadow: '0 0 0 1px var(--chakra-colors-orange-400)' }} disabled={isEmailCodeLoading} />
            </FormControl>
            <Button type="submit" size="lg" w="full" colorScheme="orange" isLoading={isEmailCodeLoading}
              loadingText={t('auth:login.signingIn')}>{t('auth:login.emailCodeVerify')}</Button>
            <HStack spacing={2} w="full" justify="space-between">
              <Link color="orange.400" fontSize="sm" onClick={handleEmailCodeLogin} cursor="pointer" _hover={{ textDecoration: 'underline' }}>
                {t('auth:login.emailCodeResend')}
              </Link>
              <Link color="orange.400" fontSize="sm" onClick={() => setView('login')} cursor="pointer" _hover={{ textDecoration: 'underline' }}>
                ← {t('auth:login.backToLogin')}
              </Link>
            </HStack>
          </VStack>
        </Box>
      </>
    );
  }

  // Offer passkey creation right after the email-code sign-in (task 5.2 / D0.5)
  if (view === 'offerPasskey') {
    return renderWrapper(
      <>
        <VStack spacing={2}>
          <Heading color="orange.400" size="lg">{t('auth:login.offerPasskeyTitle')}</Heading>
          <Text color="gray.300" fontSize="sm" textAlign="center">{t('auth:login.offerPasskeySubtitle')}</Text>
        </VStack>
        <VStack spacing={4} w="full">
          <Button size="lg" w="full" colorScheme="orange" leftIcon={<LockIcon />}
            onClick={handleOfferPasskey} isLoading={isPasskeyOfferLoading} loadingText={t('auth:login.signingIn')}>
            {t('auth:login.offerPasskeyCreate')}
          </Button>
          <Button size="lg" w="full" variant="ghost" color="gray.300" onClick={handleSkipPasskeyOffer}
            isDisabled={isPasskeyOfferLoading}>
            {t('auth:login.offerPasskeySkip')}
          </Button>
        </VStack>
      </>
    );
  }

  // Default: login view — passkey-first, passwordless (task 2.7)
  const passkeyAvailable = isPasskeySupported();

  return renderWrapper(
    <>
      {/* Title */}
      <VStack spacing={2}>
        <Heading color="orange.400" size="xl">{t('auth:login.title')}</Heading>
        <Text color="gray.300" fontSize="md" textAlign="center">{t('auth:login.subtitle')}</Text>
      </VStack>

      {/* Sign-in controls */}
      <Box as="form" w="full" onSubmit={(e: React.FormEvent) => e.preventDefault()}>
        <VStack spacing={4}>
          <FormControl isRequired>
            <FormLabel color="gray.300">{t('auth:login.emailLabel')}</FormLabel>
            <Input type="email" autoComplete="username webauthn" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="user@example.com"
              bg="gray.700" color="white" borderColor="gray.600" _hover={{ borderColor: 'gray.500' }}
              _focus={{ borderColor: 'orange.400', boxShadow: '0 0 0 1px var(--chakra-colors-orange-400)' }} disabled={isLoading} />
          </FormControl>

          {passkeyAvailable && (
            <>
              <Button type="button" size="lg" w="full" colorScheme="orange" leftIcon={<LockIcon />}
                onClick={handlePasskeyLogin} isLoading={isPasskeyLoading} loadingText={t('auth:login.signingIn')} isDisabled={isEmailCodeLoading}>
                {t('auth:login.signInWithPasskey')}
              </Button>
              <Text color="gray.400" fontSize="xs" textAlign="center">{t('auth:login.passkeyStronger')}</Text>
              <Text color="gray.400" fontSize="xs" textAlign="center">{t('auth:login.passkeyUsePhone')}</Text>
              <Text color="gray.400" fontSize="sm" textAlign="center">
                {t('auth:login.emailCodeHint')}{' '}
                <Link color="orange.400" onClick={handleEmailCodeLogin} cursor="pointer" _hover={{ textDecoration: 'underline' }}>
                  {t('auth:login.emailCodeAction')}
                </Link>
              </Text>
            </>
          )}

          {!passkeyAvailable && (
            <>
              <Button type="button" size="lg" w="full" colorScheme="orange"
                onClick={handleEmailCodeLogin} isLoading={isEmailCodeLoading} loadingText={t('auth:login.signingIn')}
                isDisabled={isPasskeyLoading}>
                {t('auth:login.emailCodeButton')}
              </Button>
              <Text color="gray.400" fontSize="xs" textAlign="center">{t('auth:login.passkeyUnsupported')}</Text>
            </>
          )}

          <Checkbox
            isChecked={sharedDevice}
            onChange={(e) => handleSharedDeviceChange(e.target.checked)}
            color="gray.400"
            size="sm"
          >
            {t('auth:login.sharedDeviceLabel')}
          </Checkbox>
        </VStack>
      </Box>
    </>
  );
}
