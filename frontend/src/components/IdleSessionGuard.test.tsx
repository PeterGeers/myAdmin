/**
 * Tests for the idle session guard (src/components/IdleSessionGuard.tsx).
 *
 * R1 (boot gate, no flash of protected content), R3 (warning in the page tree), R8.4.
 * `useAuth` is mocked; everything below it (hook, service, storage) is real.
 */

import React from 'react';
import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import { createResilientStorage, writeMarks, seedMarks } from '../services/idleSession';
import IdleSessionGuard from './IdleSessionGuard';
import { render } from '@/test-utils';

const T0 = 1_700_000_000_000;
const SUB = 'user-1';
const MIN = 60_000;

const auth = vi.hoisted(() => ({
  current: {
    user: { sub: 'user-1', email: 'a@b.c', username: 'a' } as { sub: string } | null,
    isAuthenticated: true,
    logout: vi.fn<() => Promise<void>>(),
    logoutEverywhere: vi.fn<() => Promise<void>>(),
  },
}));

vi.mock('../context/AuthContext', () => ({ useAuth: () => auth.current }));

function renderGuard(currentPage: string | null = null) {
  return render(
    <IdleSessionGuard currentPage={currentPage}>
      <div data-testid="protected-page">protected</div>
    </IdleSessionGuard>,
  );
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  auth.current = {
    user: { sub: SUB },
    isAuthenticated: true,
    logout: vi.fn<() => Promise<void>>().mockResolvedValue(undefined),
    logoutEverywhere: vi.fn<() => Promise<void>>().mockResolvedValue(undefined),
  };
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe('IdleSessionGuard', () => {
  it('renders the page when the stored session is fresh', () => {
    writeMarks(createResilientStorage(), seedMarks(T0 - MIN, SUB));
    renderGuard();
    expect(screen.getByTestId('protected-page')).toBeInTheDocument();
    expect(auth.current.logout).not.toHaveBeenCalled();
  });

  it('signs out before rendering when the stored activity is stale (R1.1, R1.3)', () => {
    writeMarks(createResilientStorage(), {
      sub: SUB,
      sessionStartedAt: T0 - 90 * MIN,
      lastActivityAt: T0 - 90 * MIN,
    });
    renderGuard();
    expect(auth.current.logout).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('protected-page')).toBeNull();
    expect(screen.getByTestId('idle-session-splash')).toBeInTheDocument();
  });

  it('renders nothing when unauthenticated', () => {
    auth.current = {
      user: null,
      isAuthenticated: false,
      logout: vi.fn(),
      logoutEverywhere: vi.fn(),
    };
    renderGuard();
    expect(screen.queryByTestId('protected-page')).toBeNull();
    expect(screen.queryByTestId('idle-session-splash')).toBeNull();
  });

  it('shows the warning at threshold minus the lead and lets the user stay (R3.1–R3.3)', () => {
    renderGuard();
    expect(screen.queryByTestId('idle-warning-banner')).toBeNull();

    act(() => {
      vi.advanceTimersByTime(55 * MIN);
    });
    expect(screen.getByTestId('idle-warning-banner')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Stay signed in' }));
    expect(screen.queryByTestId('idle-warning-banner')).toBeNull();
    expect(auth.current.logout).not.toHaveBeenCalled();
  });

  it('asks for the sign-out scope when "Nu uitloggen" is pressed (regression: pointerdown must not dismiss it first)', () => {
    renderGuard();
    act(() => {
      vi.advanceTimersByTime(55 * MIN);
    });

    const button = screen.getByRole('button', { name: 'Sign out now' });
    // Real browsers send pointerdown before click. Before the fix the pointerdown was read as
    // "activity", the banner unmounted, and this click never reached the handler — dead button.
    fireEvent.pointerDown(button);
    fireEvent.click(button);

    // An explicit human sign-out offers the same choice as the user menu; nothing is dropped yet.
    expect(auth.current.logout).not.toHaveBeenCalled();
    expect(screen.getByTestId('idle-sign-out-dialog')).toBeInTheDocument();
    expect(screen.getByTestId('idle-sign-out-dialog-here')).toBeInTheDocument();
    expect(screen.getByTestId('idle-sign-out-dialog-everywhere')).toBeInTheDocument();
    expect(screen.getByTestId('idle-sign-out-dialog-cancel')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('idle-sign-out-dialog-here'));
    expect(auth.current.logout).toHaveBeenCalledTimes(1);
    expect(auth.current.logoutEverywhere).not.toHaveBeenCalled();
  });

  it('can log out everywhere from the banner dialog (R5.4)', () => {
    renderGuard();
    act(() => {
      vi.advanceTimersByTime(55 * MIN);
    });

    fireEvent.click(screen.getByRole('button', { name: 'Sign out now' }));
    fireEvent.click(screen.getByTestId('idle-sign-out-dialog-everywhere'));

    expect(auth.current.logoutEverywhere).toHaveBeenCalledTimes(1);
    expect(auth.current.logout).not.toHaveBeenCalled();
  });

  it('cancelling the banner dialog keeps the session and re-arms the timer (R5.5)', () => {
    renderGuard();
    act(() => {
      vi.advanceTimersByTime(55 * MIN);
    });

    fireEvent.click(screen.getByRole('button', { name: 'Sign out now' }));
    fireEvent.click(screen.getByTestId('idle-sign-out-dialog-cancel'));

    expect(auth.current.logout).not.toHaveBeenCalled();
    expect(auth.current.logoutEverywhere).not.toHaveBeenCalled();
    // Re-armed: the warning is gone and the next 55 minutes pass without a sign-out.
    expect(screen.queryByTestId('idle-warning-banner')).toBeNull();
    act(() => {
      vi.advanceTimersByTime(50 * MIN);
    });
    expect(auth.current.logout).not.toHaveBeenCalled();
  });

  it('signs out at the deadline without any user action (R3.4)', () => {
    renderGuard();
    act(() => {
      vi.advanceTimersByTime(60 * MIN);
    });
    expect(auth.current.logout).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('idle-warning-banner')).toBeNull();
  });

  it('survives the StrictMode double-mount without signing out twice (R1, app wiring)', () => {
    writeMarks(createResilientStorage(), {
      sub: SUB,
      sessionStartedAt: T0 - 90 * MIN,
      lastActivityAt: T0 - 90 * MIN,
    });

    render(
      <React.StrictMode>
        <IdleSessionGuard currentPage={null}>
          <div data-testid="protected-page">protected</div>
        </IdleSessionGuard>
      </React.StrictMode>,
    );

    expect(auth.current.logout).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('protected-page')).toBeNull();
  });
});