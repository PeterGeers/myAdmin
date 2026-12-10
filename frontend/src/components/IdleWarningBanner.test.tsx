/**
 * Tests for the idle warning banner (src/components/IdleWarningBanner.tsx).
 *
 * R3 (warn + countdown + stay), R8.2 (live region, non-blocking), R9.2 (injected clock).
 * The non-blocking assertion matters: a modal version froze the page for the warn lead.
 */

import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import IdleWarningBanner from './IdleWarningBanner';
import { render } from '@/test-utils';

const T0 = 1_700_000_000_000;

function renderBanner(overrides: Partial<React.ComponentProps<typeof IdleWarningBanner>> = {}) {
  const onStay = vi.fn();
  const onSignOutNow = vi.fn();
  let clock = T0;
  const props: React.ComponentProps<typeof IdleWarningBanner> = {
    open: true,
    reason: 'idle',
    deadlineAt: T0 + 5_000,
    onStay,
    onSignOutNow,
    now: () => clock,
    ...overrides,
  };
  const view = render(<IdleWarningBanner {...props} />);
  return {
    ...view,
    onStay,
    onSignOutNow,
    advance: (ms: number) => {
      clock += ms;
      act(() => {
        vi.advanceTimersByTime(ms);
      });
    },
  };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe('IdleWarningBanner', () => {
  it('renders nothing while closed', () => {
    renderBanner({ open: false });
    expect(screen.queryByTestId('idle-warning-banner')).toBeNull();
  });

  it('is NOT a modal — the page stays interactive (R3, R8.2)', () => {
    renderBanner();
    expect(screen.getByTestId('idle-warning-banner')).toBeInTheDocument();
    // No overlay/dialog semantics: a modal would block the form behind it.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('shows the remaining time and ticks once per second', () => {
    const { advance } = renderBanner();
    expect(screen.getByText('Stay signed in?')).toBeInTheDocument();
    expect(screen.getByTestId('idle-countdown')).toHaveTextContent('0:05');

    advance(2_000);
    expect(screen.getByTestId('idle-countdown')).toHaveTextContent('0:03');
  });

  it('announces whole minutes in a polite live region, not every tick (task 6.3)', () => {
    const { advance } = renderBanner({ deadlineAt: T0 + 5 * 60_000 });
    const live = screen.getByRole('status');
    expect(live).toHaveAttribute('aria-live', 'polite');
    expect(live).toHaveTextContent('5 min left');

    advance(61_000);
    expect(live).toHaveTextContent('3 min left');
  });

  it('announces "less than a minute" in the final minute', () => {
    renderBanner();
    expect(screen.getByRole('status')).toHaveTextContent('Less than a minute left');
  });

  it('uses the ceiling copy when the ceiling is the binding limit', () => {
    renderBanner({ reason: 'ceiling' });
    expect(
      screen.getByText(/This session has reached its maximum age/, { exact: false }),
    ).toBeInTheDocument();
  });

  it('"stay signed in" calls onStay', () => {
    const { onStay } = renderBanner();
    fireEvent.click(screen.getByRole('button', { name: 'Stay signed in' }));
    expect(onStay).toHaveBeenCalledTimes(1);
  });

  it('Escape means stay signed in (R3.3)', () => {
    const { onStay, onSignOutNow } = renderBanner();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onStay).toHaveBeenCalledTimes(1);
    expect(onSignOutNow).not.toHaveBeenCalled();
  });

  it('"sign out now" calls onSignOutNow', () => {
    const { onSignOutNow } = renderBanner();
    fireEvent.click(screen.getByRole('button', { name: 'Sign out now' }));
    expect(onSignOutNow).toHaveBeenCalledTimes(1);
  });

  it('carries the data-idle-warning marker the hook uses to ignore in-banner activity', () => {
    renderBanner();
    expect(screen.getByTestId('idle-warning-banner')).toHaveAttribute('data-idle-warning');
  });
});