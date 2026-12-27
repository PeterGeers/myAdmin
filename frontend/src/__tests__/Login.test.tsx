/**
 * Unit tests for Login.tsx (passwordless: passkey + email code)
 *
 * - Passkey-first controls + the email-code fallback
 * - Email code → offer passkey creation (tasks 5.1/5.2)
 * - The email/password fallback was retired (task 2.7 / D0.5)
 *
 * spec Common/cognito-token-hardening
 */

import { vi, describe, it, expect, beforeEach } from 'vitest';
import Login from '../pages/Login';
import { render, screen, fireEvent, waitFor } from '@/test-utils';

const mockSignInWithPasskey = vi.fn();
const mockIsPasskeySupported = vi.fn();
const mockSignInWithEmailCode = vi.fn();
const mockConfirmEmailCode = vi.fn();
const mockRegisterPasskey = vi.fn();
const mockSetSharedDevice = vi.fn();

vi.mock('../services/authService', () => ({
  signInWithPasskey: (...args: unknown[]) => mockSignInWithPasskey(...args),
  isPasskeySupported: () => mockIsPasskeySupported(),
  signInWithEmailCode: (...args: unknown[]) => mockSignInWithEmailCode(...args),
  confirmEmailCode: (...args: unknown[]) => mockConfirmEmailCode(...args),
  registerPasskey: (...args: unknown[]) => mockRegisterPasskey(...args),
}));

vi.mock('../config/sharedDevice', () => ({
  isSharedDevice: () => false,
  setSharedDevice: (...args: unknown[]) => mockSetSharedDevice(...args),
}));

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock('../config', () => ({
  buildApiUrl: (path: string) => `http://localhost:5000${path}`,
}));

describe('Login', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockIsPasskeySupported.mockReturnValue(true);
  });

  it('renders the passkey-first login with an email field and passkey + email-code buttons', () => {
    render(<Login />);
    expect(screen.getByText('auth:login.title')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('user@example.com')).toBeInTheDocument();
    expect(screen.getByText('auth:login.signInWithPasskey')).toBeInTheDocument();
    // passkey available → the email-code affordance is the link, not a button
    expect(screen.getByText('auth:login.emailCodeAction')).toBeInTheDocument();
  });

  it('marks the username field for passkey autofill (autocomplete="username webauthn")', () => {
    render(<Login />);
    expect(screen.getByPlaceholderText('user@example.com')).toHaveAttribute('autocomplete', 'username webauthn');
  });

  it('shows the passkey "stronger than a password" hint when passkeys are supported', () => {
    mockIsPasskeySupported.mockReturnValue(true);
    render(<Login />);
    expect(screen.getByText('auth:login.passkeyStronger')).toBeInTheDocument();
  });

  it('shows the cross-device "use your phone" hint when passkeys are supported (task 3.2)', () => {
    mockIsPasskeySupported.mockReturnValue(true);
    render(<Login />);
    expect(screen.getByText('auth:login.passkeyUsePhone')).toBeInTheDocument();
  });

  it('offers a shared-device toggle that switches token storage (task 4.1)', () => {
    render(<Login />);
    fireEvent.click(screen.getByRole('checkbox'));
    expect(mockSetSharedDevice).toHaveBeenCalledWith(true);
  });

  it('hides the passkey button and shows the unsupported hint when passkeys are unavailable', () => {
    mockIsPasskeySupported.mockReturnValue(false);
    render(<Login />);
    expect(screen.queryByText('auth:login.signInWithPasskey')).not.toBeInTheDocument();
    expect(screen.getByText('auth:login.passkeyUnsupported')).toBeInTheDocument();
    // email-code remains available as the fallback
    expect(screen.getByText('auth:login.emailCodeButton')).toBeInTheDocument();
  });

  it('calls signInWithPasskey with the email and completes on success', async () => {
    mockSignInWithPasskey.mockResolvedValue({ isSignedIn: true });
    const onLoginSuccess = vi.fn();
    render(<Login onLoginSuccess={onLoginSuccess} />);

    fireEvent.change(screen.getByPlaceholderText('user@example.com'), { target: { value: 'test@example.com' } });
    fireEvent.click(screen.getByText('auth:login.signInWithPasskey'));

    await waitFor(() => {
      expect(mockSignInWithPasskey).toHaveBeenCalledWith('test@example.com');
      expect(onLoginSuccess).toHaveBeenCalled();
    });
  });

  it('does NOT render the retired password UI (task 2.7)', () => {
    render(<Login />);
    expect(screen.queryByText('auth:login.passwordLabel')).not.toBeInTheDocument();
    expect(screen.queryByText('auth:login.signInButton')).not.toBeInTheDocument();
    expect(screen.queryByText('auth:login.usePasswordInstead')).not.toBeInTheDocument();
    expect(screen.queryByText('auth:login.resetPassword')).not.toBeInTheDocument();
    expect(screen.queryByText('auth:login.forgotPassword')).not.toBeInTheDocument();
  });

  it('sends an email code, shows the code view, then offers and creates a passkey', async () => {
    mockSignInWithEmailCode.mockResolvedValue({ isSignedIn: false, nextStep: { signInStep: 'CONFIRM_SIGN_IN_WITH_EMAIL_CODE' } });
    mockConfirmEmailCode.mockResolvedValue({ isSignedIn: true });
    const onLoginSuccess = vi.fn();
    render(<Login onLoginSuccess={onLoginSuccess} />);

    fireEvent.change(screen.getByPlaceholderText('user@example.com'), { target: { value: 'test@example.com' } });
    fireEvent.click(screen.getByText('auth:login.emailCodeAction'));

    await waitFor(() => expect(screen.getByText('auth:login.emailCodeTitle')).toBeInTheDocument());
    expect(mockSignInWithEmailCode).toHaveBeenCalledWith('test@example.com');

    fireEvent.change(screen.getByPlaceholderText('123456'), { target: { value: '654321' } });
    fireEvent.click(screen.getByText('auth:login.emailCodeVerify'));

    await waitFor(() => expect(screen.getByText('auth:login.offerPasskeyTitle')).toBeInTheDocument());
    expect(mockConfirmEmailCode).toHaveBeenCalledWith('654321');

    fireEvent.click(screen.getByText('auth:login.offerPasskeyCreate'));
    await waitFor(() => {
      expect(mockRegisterPasskey).toHaveBeenCalled();
      expect(onLoginSuccess).toHaveBeenCalled();
    });
  });

  it('skips the passkey offer and completes the login', async () => {
    mockSignInWithEmailCode.mockResolvedValue({ isSignedIn: false });
    mockConfirmEmailCode.mockResolvedValue({ isSignedIn: true });
    const onLoginSuccess = vi.fn();
    render(<Login onLoginSuccess={onLoginSuccess} />);

    fireEvent.change(screen.getByPlaceholderText('user@example.com'), { target: { value: 'test@example.com' } });
    fireEvent.click(screen.getByText('auth:login.emailCodeAction'));
    await waitFor(() => expect(screen.getByText('auth:login.emailCodeTitle')).toBeInTheDocument());

    fireEvent.change(screen.getByPlaceholderText('123456'), { target: { value: '111111' } });
    fireEvent.click(screen.getByText('auth:login.emailCodeVerify'));
    await waitFor(() => expect(screen.getByText('auth:login.offerPasskeyTitle')).toBeInTheDocument());

    fireEvent.click(screen.getByText('auth:login.offerPasskeySkip'));
    await waitFor(() => expect(onLoginSuccess).toHaveBeenCalled());
  });
});
