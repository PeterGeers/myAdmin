/**
 * Tests for the idle-session hook (src/hooks/useIdleSession.ts).
 *
 * Covers the boot gate, the periodic evaluation, the deadline timer, activity resets, visibility,
 * cross-tab storage events, cleanup, and the road-route draft (R1, R2, R3, R4, R6, R7, R9.2).
 */

import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SESSION_POLICY_DEFAULTS, resolvePolicy } from '../../config/sessionPolicy';
import {
  DRAFT_KEY,
  SESSION_MARK_KEYS,
  createMemoryStorage,
  readMarks,
  seedMarks,
  writeMarks,
  type StorageLike,
} from '../../services/idleSession';
import { useIdleSession, type UseIdleSessionOptions } from '../useIdleSession';

const T0 = 1_700_000_000_000;
const SUB = 'user-1';
const MIN = 60_000;

interface Harness {
  view: ReturnType<typeof renderHook<ReturnType<typeof useIdleSession>, UseIdleSessionOptions>>;
  storage: StorageLike;
  draftStorage: StorageLike;
  onExpire: ReturnType<typeof vi.fn>;
  advance: (ms: number) => void;
}

function setup(overrides: Partial<UseIdleSessionOptions> = {}): Harness {
  let clock = T0;
  const storage = createMemoryStorage();
  const draftStorage = createMemoryStorage();
  const onExpire = vi.fn();

  const props: UseIdleSessionOptions = {
    pageId: null,
    sub: SUB,
    isAuthenticated: true,
    onExpire,
    storage,
    draftStorage,
    now: () => clock,
    // Explicit policy: these tests must not depend on the ambient VITE_* idle knobs. Page overrides
    // still apply, so the road-route draft tests work.
    policy: resolvePolicy(overrides.pageId ?? null, SESSION_POLICY_DEFAULTS),
    ...overrides,
  };

  const view = renderHook(() => useIdleSession(props));

  const advance = (ms: number): void => {
    clock += ms;
    act(() => {
      vi.advanceTimersByTime(ms);
    });
  };

  return { view, storage, draftStorage, onExpire, advance };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe('boot check (R1)', () => {
  it('seeds marks and becomes active when none are stored', () => {
    const { view, storage } = setup();
    expect(view.result.current.phase).toBe('active');
    expect(readMarks(storage, SUB)).toStrictEqual(seedMarks(T0, SUB));
  });

  it('expires before the page is usable when the stored activity is stale', () => {
    const storage = createMemoryStorage();
    writeMarks(storage, { sub: SUB, sessionStartedAt: T0 - 61 * MIN, lastActivityAt: T0 - 61 * MIN });
    const { view, onExpire } = setup({ storage });

    expect(view.result.current.phase).toBe('ended');
    expect(onExpire).toHaveBeenCalledTimes(1);
    expect(onExpire).toHaveBeenCalledWith('idle');
    expect(readMarks(storage, SUB)).toBeNull();
  });

  it('expires on boot when the hard ceiling has passed, even with fresh activity', () => {
    const storage = createMemoryStorage();
    writeMarks(storage, {
      sub: SUB,
      sessionStartedAt: T0 - 2 * 3_600_000,
      lastActivityAt: T0 - MIN,
    });
    const { view, onExpire } = setup({
      storage,
      policy: { ...SESSION_POLICY_DEFAULTS, hardCeilingHours: 1 },
    });

    expect(view.result.current.phase).toBe('ended');
    expect(onExpire).toHaveBeenCalledWith('ceiling');
  });

  it('does not write marks for a different user', () => {
    const storage = createMemoryStorage();
    writeMarks(storage, seedMarks(T0, 'someone-else'));
    const { view } = setup({ storage });
    // A mismatched sub is discarded and re-seeded for the current user (R1.6).
    expect(view.result.current.phase).toBe('active');
    expect(readMarks(storage, SUB)?.lastActivityAt).toBe(T0);
  });
});

describe('idle evaluation (R2, R3)', () => {
  it('stays active before the threshold', () => {
    const { view, onExpire, advance } = setup();
    advance(54 * MIN);
    expect(view.result.current.phase).toBe('active');
    expect(onExpire).not.toHaveBeenCalled();
  });

  it('warns at threshold minus the warn lead', () => {
    const { view, advance } = setup();
    advance(55 * MIN);
    expect(view.result.current.phase).toBe('warning');
    expect(view.result.current.reason).toBe('idle');
    expect(view.result.current.deadlineAt).toBe(T0 + 60 * MIN);
  });

  it('signs out at the deadline exactly once', () => {
    const { view, onExpire, advance } = setup();
    advance(55 * MIN);
    advance(5 * MIN);
    expect(view.result.current.phase).toBe('ended');
    expect(onExpire).toHaveBeenCalledTimes(1);
    advance(60 * MIN);
    expect(onExpire).toHaveBeenCalledTimes(1);
  });

  it('"stay signed in" clears the warning and prevents the sign-out', () => {
    const { view, onExpire, advance } = setup();
    advance(55 * MIN);
    act(() => view.result.current.staySignedIn());
    expect(view.result.current.phase).toBe('active');
    expect(view.result.current.deadlineAt).toBeNull();
    advance(4 * MIN);
    expect(onExpire).not.toHaveBeenCalled();
  });

  it('user activity resets the countdown', () => {
    const { view, onExpire, advance } = setup();
    advance(50 * MIN);
    act(() => {
      window.dispatchEvent(new Event('keydown'));
    });
    advance(50 * MIN);
    expect(onExpire).not.toHaveBeenCalled();
    expect(view.result.current.phase).toBe('active');
  });

  it('ignores interaction that originates inside the warning (regression)', () => {
    const { view, advance } = setup();
    advance(55 * MIN);
    expect(view.result.current.phase).toBe('warning');

    // A press on the banner's own button must NOT be read as "the user is still here"; otherwise the
    // button unmounts on pointerdown and its click never fires.
    const banner = document.createElement('div');
    banner.setAttribute('data-idle-warning', '');
    const button = document.createElement('button');
    banner.appendChild(button);
    document.body.appendChild(banner);
    act(() => {
      button.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }));
    });

    expect(view.result.current.phase).toBe('warning');
    banner.remove();
  });

  it('re-evaluates immediately when the tab becomes visible again (R2.4)', () => {
    const { view, onExpire, advance } = setup();
    advance(60 * MIN + 1);
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(view.result.current.phase).toBe('ended');
    expect(onExpire).toHaveBeenCalledTimes(1);
  });

  it('"sign out now" ends the session once', () => {
    const { view, onExpire } = setup();
    act(() => view.result.current.signOutNow());
    act(() => view.result.current.signOutNow());
    expect(view.result.current.phase).toBe('ended');
    expect(onExpire).toHaveBeenCalledTimes(1);
  });
});

describe('cross-tab (R7)', () => {
  it('adopts newer activity written by another tab', () => {
    const { view, onExpire, advance } = setup();
    advance(60 * MIN - 1);
    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: SESSION_MARK_KEYS.lastActivityAt,
          newValue: String(T0 + 59 * MIN),
        }),
      );
    });
    advance(30 * MIN);
    // Adopted at T0+59m ⇒ the idle deadline is T0+119m, so T0+89m is still active.
    expect(view.result.current.phase).toBe('active');
    expect(onExpire).not.toHaveBeenCalled();
  });

  it('follows a sign-out performed in another tab', () => {
    const { view, onExpire } = setup();
    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', { key: SESSION_MARK_KEYS.lastActivityAt, newValue: null }),
      );
    });
    expect(view.result.current.phase).toBe('ended');
    expect(onExpire).toHaveBeenCalledTimes(1);
  });

  it('ignores unrelated storage keys', () => {
    const { view, onExpire } = setup();
    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', { key: 'something-else', newValue: 'x' }),
      );
    });
    expect(view.result.current.phase).toBe('active');
    expect(onExpire).not.toHaveBeenCalled();
  });
});

describe('cleanup', () => {
  it('stops timers and listeners on unmount', () => {
    const { view, onExpire, advance } = setup();
    view.unmount();
    advance(3 * 60 * MIN);
    expect(onExpire).not.toHaveBeenCalled();
  });
});

describe('road-route draft (R4)', () => {
  it('saves a debounced draft only where the policy preserves it', () => {
    const { view, draftStorage, advance } = setup({ pageId: 'zzp-trip-quick' });
    act(() => view.result.current.saveDraft({ startKm: '1000' }));
    expect(draftStorage.getItem(DRAFT_KEY)).toBeNull();
    advance(1_000);
    expect(draftStorage.getItem(DRAFT_KEY)).not.toBeNull();
  });

  it('is a no-op for a page without draft preservation', () => {
    const { view, draftStorage, advance } = setup({ pageId: null });
    act(() => view.result.current.saveDraft({ startKm: '1000' }));
    advance(5_000);
    expect(draftStorage.getItem(DRAFT_KEY)).toBeNull();
    expect(view.result.current.loadDraft()).toBeNull();
  });

  it('loads back the saved form and clears it on demand', () => {
    const { view, draftStorage, advance } = setup({ pageId: 'zzp-trip-quick' });
    act(() => view.result.current.saveDraft({ startKm: '1000', endKm: '1012' }));
    advance(1_000);
    expect(view.result.current.loadDraft()).toStrictEqual({ startKm: '1000', endKm: '1012' });
    act(() => view.result.current.clearDraft());
    expect(draftStorage.getItem(DRAFT_KEY)).toBeNull();
  });

  it('clears a pending draft write when the session ends', () => {
    const { view, draftStorage, advance } = setup({ pageId: 'zzp-trip-quick' });
    act(() => view.result.current.saveDraft({ startKm: '1' }));
    act(() => view.result.current.signOutNow());
    advance(5_000);
    expect(draftStorage.getItem(DRAFT_KEY)).toBeNull();
  });
});