/**
 * Tests for the shared sign-out scope dialog (R5.2–R5.5).
 *
 * Both explicit entry points (user menu, idle banner) render this one component, so the three
 * choices and the "cancel performs nothing" rule are pinned here once.
 */

import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import '../i18n';
import SignOutDialog from './SignOutDialog';
import { render } from '@/test-utils';

function renderDialog(overrides: Partial<React.ComponentProps<typeof SignOutDialog>> = {}) {
  const onClose = vi.fn();
  const onSignOutHere = vi.fn();
  const onLogoutEverywhere = vi.fn();
  render(
    <SignOutDialog
      isOpen
      onClose={onClose}
      onSignOutHere={onSignOutHere}
      onLogoutEverywhere={onLogoutEverywhere}
      {...overrides}
    />,
  );
  return { onClose, onSignOutHere, onLogoutEverywhere };
}

describe('SignOutDialog', () => {
  it('offers exactly three choices: cancel, everywhere, this device (R5.2)', () => {
    renderDialog();
    expect(screen.getByTestId('sign-out-dialog')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Log out everywhere' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'This device' })).toBeInTheDocument();
  });

  it('"this device" performs only the client sign-out', () => {
    const { onSignOutHere, onLogoutEverywhere, onClose } = renderDialog();
    fireEvent.click(screen.getByTestId('sign-out-dialog-here'));
    expect(onSignOutHere).toHaveBeenCalledTimes(1);
    expect(onLogoutEverywhere).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it('"everywhere" performs only the global sign-out', () => {
    const { onSignOutHere, onLogoutEverywhere } = renderDialog();
    fireEvent.click(screen.getByTestId('sign-out-dialog-everywhere'));
    expect(onLogoutEverywhere).toHaveBeenCalledTimes(1);
    expect(onSignOutHere).not.toHaveBeenCalled();
  });

  it('cancel performs neither sign-out (R5.5)', () => {
    const { onClose, onSignOutHere, onLogoutEverywhere } = renderDialog();
    fireEvent.click(screen.getByTestId('sign-out-dialog-cancel'));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onSignOutHere).not.toHaveBeenCalled();
    expect(onLogoutEverywhere).not.toHaveBeenCalled();
  });

  it('uses the caller-supplied test id prefix so two instances stay distinguishable', () => {
    renderDialog({ testId: 'idle-sign-out-dialog' });
    expect(screen.getByTestId('idle-sign-out-dialog')).toBeInTheDocument();
    expect(screen.getByTestId('idle-sign-out-dialog-here')).toBeInTheDocument();
  });

  it('renders nothing while closed', () => {
    renderDialog({ isOpen: false });
    expect(screen.queryByTestId('sign-out-dialog')).toBeNull();
  });
});