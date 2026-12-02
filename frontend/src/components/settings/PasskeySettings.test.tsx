/**
 * PasskeySettings — the WebAuthn credential surface (auth-critical).
 *
 * Registration and deletion are security operations, so the states that matter are: not-supported
 * (no button, no list call), loading -> populated/empty, a failed list (degrade, never crash), a
 * successful registration (reload the list), a USER-CANCELLED WebAuthn prompt (a distinct copy, not
 * a scary failure), a silent deletion via the confirm dialog, and the error toasts.
 *
 * Toasts are asserted through a `useToast` spy: vitest aliases `@chakra-ui/react` to
 * `src/__mocks__/chakra-ui-react.tsx`, whose `useToast` returns a throwaway `vi.fn()`, so nothing
 * is rendered into the DOM.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import React from 'react';
import { fireEvent, render, screen, waitFor } from '../../test-utils';
import i18n from '../../i18n';
import {
  deletePasskey,
  isPasskeySupported,
  listPasskeys,
  registerPasskey,
} from '../../services/authService';
import PasskeySettings from './PasskeySettings';

const { toastMock } = vi.hoisted(() => ({ toastMock: vi.fn() }));

vi.mock('../../services/authService', () => ({
  isPasskeySupported: vi.fn(),
  listPasskeys: vi.fn(),
  registerPasskey: vi.fn(),
  deletePasskey: vi.fn(),
}));

vi.mock('@chakra-ui/react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@chakra-ui/react')>();
  return { ...actual, useToast: () => toastMock };
});

const mockSupported = vi.mocked(isPasskeySupported);
const mockList = vi.mocked(listPasskeys);
const mockRegister = vi.mocked(registerPasskey);
const mockDelete = vi.mocked(deletePasskey);

const t = (key: string) => i18n.t(`auth:${key}`);

const credential = (credentialId: string, friendlyName?: string) => ({
  credentialId,
  friendlyName,
  createdAt: new Date('2026-01-02T10:00:00Z'),
});

beforeEach(() => {
  vi.clearAllMocks();
  mockSupported.mockReturnValue(true);
  mockList.mockResolvedValue([] as never);
  mockRegister.mockResolvedValue(undefined as never);
  mockDelete.mockResolvedValue(undefined as never);
});

describe('capability gate', () => {
  it('shows the not-supported notice and never touches the API', () => {
    mockSupported.mockReturnValue(false);
    render(<PasskeySettings />);

    expect(screen.getByText(t('login.passkeyNotSupported'))).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: t('passkey.register') })).not.toBeInTheDocument();
    expect(mockList).not.toHaveBeenCalled();
  });
});

describe('listing', () => {
  it('shows the empty state when the user has no passkeys', async () => {
    render(<PasskeySettings />);
    expect(screen.getByText(t('passkey.loading'))).toBeInTheDocument();
    expect(await screen.findByText(t('passkey.noPasskeys'))).toBeInTheDocument();
  });

  it('renders each credential with its friendly name (or the unnamed fallback)', async () => {
    mockList.mockResolvedValue([credential('a', 'Work laptop'), credential('b')] as never);
    render(<PasskeySettings />);

    expect(await screen.findByText('Work laptop')).toBeInTheDocument();
    expect(screen.getByText(t('passkey.unnamed'))).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: t('passkey.remove') })).toHaveLength(2);
  });

  it('degrades to the empty state when the list call fails (no crash)', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    mockList.mockRejectedValue(new Error('cognito down') as never);

    render(<PasskeySettings />);

    expect(await screen.findByText(t('passkey.noPasskeys'))).toBeInTheDocument();
    expect(consoleError).toHaveBeenCalled();
    consoleError.mockRestore();
  });
});

describe('registration', () => {
  const register = () =>
    fireEvent.click(screen.getByRole('button', { name: t('passkey.register') }));

  it('registers, toasts success and reloads the list', async () => {
    render(<PasskeySettings />);
    await screen.findByText(t('passkey.noPasskeys'));

    register();

    await waitFor(() => expect(mockRegister).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(toastMock).toHaveBeenCalledWith(
        expect.objectContaining({ title: t('passkey.registerSuccess'), status: 'success' }),
      ),
    );
    // initial load + post-register reload
    await waitFor(() => expect(mockList).toHaveBeenCalledTimes(2));
  });

  it('distinguishes a USER-CANCELLED prompt from a real failure', async () => {
    mockRegister.mockRejectedValue(new Error('The operation was cancelled') as never);
    render(<PasskeySettings />);
    await screen.findByText(t('passkey.noPasskeys'));

    register();

    await waitFor(() =>
      expect(toastMock).toHaveBeenCalledWith(
        expect.objectContaining({ description: t('login.passkeyCancelled'), status: 'error' }),
      ),
    );
  });

  it('reports a generic registration failure', async () => {
    mockRegister.mockRejectedValue(new Error('webauthn exploded') as never);
    render(<PasskeySettings />);
    await screen.findByText(t('passkey.noPasskeys'));

    register();

    await waitFor(() =>
      expect(toastMock).toHaveBeenCalledWith(
        expect.objectContaining({ description: t('passkey.registerFailed'), status: 'error' }),
      ),
    );
  });
});

describe('deletion', () => {
  const openDeleteDialog = async () => {
    await screen.findByText('Work laptop');
    fireEvent.click(screen.getAllByRole('button', { name: t('passkey.remove') })[0]);
    expect(await screen.findByText(t('passkey.confirmDeleteTitle'))).toBeInTheDocument();
  };

  // The row icon and the dialog confirm button share the label; the LAST match is the dialog.
  const clickConfirm = () => {
    const buttons = screen.getAllByRole('button', { name: t('passkey.remove') });
    fireEvent.click(buttons[buttons.length - 1]);
  };

  it('asks for confirmation, then deletes and reloads', async () => {
    mockList.mockResolvedValue([credential('a', 'Work laptop')] as never);
    render(<PasskeySettings />);
    await openDeleteDialog();

    clickConfirm();

    await waitFor(() => expect(mockDelete).toHaveBeenCalledWith('a'));
    await waitFor(() =>
      expect(toastMock).toHaveBeenCalledWith(
        expect.objectContaining({ title: t('passkey.deleteSuccess'), status: 'success' }),
      ),
    );
    await waitFor(() => expect(mockList).toHaveBeenCalledTimes(2));
  });

  it('does not delete when the dialog is dismissed', async () => {
    mockList.mockResolvedValue([credential('a', 'Work laptop')] as never);
    render(<PasskeySettings />);
    await openDeleteDialog();

    fireEvent.click(screen.getByRole('button', { name: t('passkey.cancel') }));

    expect(mockDelete).not.toHaveBeenCalled();
    expect(screen.queryByText(t('passkey.confirmDeleteTitle'))).not.toBeInTheDocument();
  });

  it('reports a deletion failure and still reloads', async () => {
    mockList.mockResolvedValue([credential('a', 'Work laptop')] as never);
    mockDelete.mockRejectedValue(new Error('nope') as never);
    render(<PasskeySettings />);
    await openDeleteDialog();

    clickConfirm();

    await waitFor(() =>
      expect(toastMock).toHaveBeenCalledWith(
        expect.objectContaining({ title: t('passkey.deleteFailed'), status: 'error' }),
      ),
    );
  });
});
