/**
 * Idle-session hook — the only place that owns timers, listeners and persistence.
 *
 * Behaviour lives in the pure layer (`services/idleSession.ts`); this hook wires it to the DOM:
 * activity listeners, a periodic evaluation, an immediate re-check on `visibilitychange`, cross-tab
 * `storage` events, the deadline timer that guarantees an on-time sign-out, and the road-route draft.
 *
 * Design references: `.kiro/specs/Common/_archive/app-session-idle/design.md` §4–§7 (R1, R2, R3, R4, R6, R7).
 *
 * @module hooks/useIdleSession
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { SessionPolicy } from '../config/sessionPolicy';
import { resolvePolicy } from '../config/sessionPolicy';
import {
  HOUR_MS,
  SESSION_MARK_KEYS,
  clearDraft as clearDraftInStorage,
  clearMarks,
  createResilientStorage,
  evaluateSession,
  readDraft,
  readMarks,
  recordActivity,
  seedMarks,
  writeDraft,
  writeMarks,
  type SessionMarks,
  type SessionReason,
  type StorageLike,
} from '../services/idleSession';

/** Persist activity at most once per interval (R2.1). */
export const PERSIST_THROTTLE_MS = 15_000;
/** Debounce for the road-route draft (R4.3). */
export const DRAFT_DEBOUNCE_MS = 1_000;
/** Events that count as activity; all are passive listeners. */
const ACTIVITY_EVENTS = ['pointerdown', 'keydown', 'wheel', 'touchstart', 'scroll'] as const;

export type IdlePhase = 'checking' | 'active' | 'warning' | 'ended';

export interface UseIdleSessionOptions {
  /** Page id used for per-page policy resolution (R4.1). */
  pageId: string | null;
  /** Current Cognito `sub`; marks are bound to it (R1.6). */
  sub: string;
  isAuthenticated: boolean;
  /** Called once when the session must end; the guard passes `logout()`. */
  onExpire: (reason: SessionReason) => void | Promise<void>;
  policy?: SessionPolicy;
  storage?: StorageLike;
  draftStorage?: StorageLike;
  /** Injected clock (R9.2) — tests pass a mutable fake. */
  now?: () => number;
}

export interface IdleSessionApi {
  phase: IdlePhase;
  reason: SessionReason | null;
  /** Absolute timestamp of the deadline shown in the dialog. */
  deadlineAt: number | null;
  staySignedIn: () => void;
  signOutNow: () => void;
  saveDraft: (form: unknown) => void;
  loadDraft: <T>() => T | null;
  clearDraft: () => void;
}

export function useIdleSession(options: UseIdleSessionOptions): IdleSessionApi {
  const { isAuthenticated, sub, onExpire, pageId } = options;

  const now = useMemo(() => options.now ?? (() => Date.now()), [options.now]);
  const policy = useMemo(() => options.policy ?? resolvePolicy(pageId), [options.policy, pageId]);
  const storage = useMemo(() => options.storage ?? createResilientStorage(), [options.storage]);
  const draftStorage = useMemo(
    () =>
      options.draftStorage ??
      createResilientStorage(() =>
        typeof window === 'undefined' ? undefined : window.sessionStorage,
      ),
    [options.draftStorage],
  );

  const [phase, setPhase] = useState<IdlePhase>('checking');
  const [reason, setReason] = useState<SessionReason | null>(null);
  const [deadlineAt, setDeadlineAt] = useState<number | null>(null);

  const marksRef = useRef<SessionMarks | null>(null);
  const lastPersistRef = useRef(0);
  const bootRanRef = useRef(false);
  const finishedRef = useRef(false);
  const draftTimerRef = useRef<number | null>(null);

  /** End the session exactly once, always clearing local state first (R3.4, R5.5, R7.4). */
  const finish = useCallback(
    (expiryReason: SessionReason) => {
      if (finishedRef.current) return;
      finishedRef.current = true;
      if (draftTimerRef.current !== null) {
        window.clearTimeout(draftTimerRef.current);
        draftTimerRef.current = null;
      }
      clearMarks(storage);
      clearDraftInStorage(draftStorage);
      marksRef.current = null;
      setReason(expiryReason);
      setDeadlineAt(null);
      setPhase('ended');
      void Promise.resolve(onExpire(expiryReason)).catch(() => {
        // The caller fails closed by clearing its own state; nothing to recover here.
      });
    },
    [storage, draftStorage, onExpire],
  );

  /** Boot check: seed, adopt, or expire before the first page paints (R1). */
  useEffect(() => {
    if (!isAuthenticated || !sub || bootRanRef.current) return;
    bootRanRef.current = true;

    const started = now();
    const stored = readMarks(storage, sub);

    if (!stored) {
      const seeded = seedMarks(started, sub);
      marksRef.current = seeded;
      lastPersistRef.current = started;
      writeMarks(storage, seeded);
      setPhase('active');
      return;
    }

    marksRef.current = stored;
    lastPersistRef.current = started;

    const decision = evaluateSession(started, stored, policy);
    if (decision.kind === 'expire') {
      finish(decision.reason);
      return;
    }
    if (decision.kind === 'warn') {
      setReason(decision.reason);
      setDeadlineAt(started + decision.remainingMs);
      setPhase('warning');
      return;
    }
    setPhase('active');
  }, [isAuthenticated, sub, now, storage, policy, finish]);

  /** Close an open warning without ending the session (shared by activity + cross-tab adoption). */
  const clearWarning = useCallback(() => {
    setReason(null);
    setDeadlineAt(null);
    setPhase((current) => (current === 'warning' ? 'active' : current));
  }, []);

  /** Update the marks only. Never dismisses the warning — that decision belongs to the caller. */
  const noteActivity = useCallback(() => {
    const marks = marksRef.current;
    if (!marks || finishedRef.current) return;
    const at = now();
    const updated = recordActivity(marks, at);
    marksRef.current = updated;
    if (at - lastPersistRef.current >= PERSIST_THROTTLE_MS) {
      writeMarks(storage, updated);
      lastPersistRef.current = at;
    }
  }, [now, storage]);

  /**
   * Document-level activity: any real interaction keeps the session alive and closes the warning.
   *
   * Events originating INSIDE the warning are ignored. Without this, pressing "Nu uitloggen" is read
   * as "the user is still here": its `pointerdown` dismissed the banner, the element unmounted, and
   * the following `click` never reached the handler — the sign-out button was dead.
   */
  const onDocumentActivity = useCallback(
    (event: Event) => {
      const target = event.target as Element | null;
      if (target && typeof target.closest === 'function' && target.closest('[data-idle-warning]')) {
        return;
      }
      noteActivity();
      clearWarning();
    },
    [noteActivity, clearWarning],
  );

  /** Explicit "stay signed in" from the banner — resets regardless of the event target. */
  const staySignedIn = useCallback(() => {
    noteActivity();
    clearWarning();
  }, [noteActivity, clearWarning]);

  /** Evaluate now and move between active / warning / ended (R2.3, R6.1). */
  const tick = useCallback(() => {
    const marks = marksRef.current;
    if (!marks || finishedRef.current) return;
    const at = now();
    const decision = evaluateSession(at, marks, policy);

    if (decision.kind === 'expire') {
      finish(decision.reason);
      return;
    }
    if (decision.kind === 'warn') {
      setReason(decision.reason);
      setDeadlineAt(at + decision.remainingMs);
      setPhase((current) => (current === 'warning' ? current : 'warning'));
      return;
    }
    setReason(null);
    setDeadlineAt(null);
    setPhase((current) => (current === 'active' ? current : 'active'));
  }, [now, policy, finish]);

  const sessionLive = isAuthenticated && (phase === 'active' || phase === 'warning');

  /** Passive activity listeners (R2.1). */
  useEffect(() => {
    if (!sessionLive) return;
    ACTIVITY_EVENTS.forEach((event) =>
      window.addEventListener(event, onDocumentActivity, { passive: true }),
    );
    return () => {
      ACTIVITY_EVENTS.forEach((event) => window.removeEventListener(event, onDocumentActivity));
    };
  }, [sessionLive, onDocumentActivity]);

  /** Periodic evaluation (R2.5) — bounded by `checkIntervalSeconds`. */
  useEffect(() => {
    if (!sessionLive) return;
    const interval = window.setInterval(tick, policy.checkIntervalSeconds * 1000);
    tick();
    return () => window.clearInterval(interval);
  }, [sessionLive, tick, policy.checkIntervalSeconds]);

  /** Immediate re-check when the tab becomes visible again (R2.4). */
  useEffect(() => {
    if (!isAuthenticated) return;
    const onVisibility = (): void => {
      if (document.visibilityState === 'visible') tick();
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [isAuthenticated, tick]);

  /** Deadline timer: guarantees an on-time sign-out, not "at most one interval late" (R3.4). */
  useEffect(() => {
    if (phase !== 'warning' || deadlineAt === null) return;
    const delay = Math.max(0, deadlineAt - now());
    const timer = window.setTimeout(() => finish(reason ?? 'idle'), delay);
    return () => window.clearTimeout(timer);
  }, [phase, deadlineAt, reason, now, finish]);

  /** Cross-tab: adopt newer activity, or follow a sign-out from another tab (R7.2, R7.3). */
  useEffect(() => {
    if (!isAuthenticated) return;
    const onStorage = (event: StorageEvent): void => {
      if (event.key !== SESSION_MARK_KEYS.lastActivityAt) return;
      if (event.newValue === null) {
        finish('idle');
        return;
      }
      if (finishedRef.current) return;
      const marks = marksRef.current;
      const next = Number(event.newValue);
      if (!marks || !Number.isFinite(next)) return;
      if (next > marks.lastActivityAt) {
        marksRef.current = { ...marks, lastActivityAt: next };
        // Another tab is active, so an open warning here is stale — closing it also disarms the
        // deadline timer, which would otherwise sign this tab out anyway (R7.2).
        clearWarning();
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [isAuthenticated, finish, clearWarning]);

  /** Road-route draft, debounced; a no-op unless the page policy preserves drafts (R4.3–R4.6). */
  const saveDraft = useCallback(
    (form: unknown) => {
      if (!policy.preserveDraft) return;
      if (draftTimerRef.current !== null) window.clearTimeout(draftTimerRef.current);
      draftTimerRef.current = window.setTimeout(() => {
        draftTimerRef.current = null;
        writeDraft(draftStorage, { savedAt: now(), form });
      }, DRAFT_DEBOUNCE_MS);
    },
    [policy.preserveDraft, draftStorage, now],
  );

  const clearDraftTimer = useCallback(() => {
    if (draftTimerRef.current !== null) {
      window.clearTimeout(draftTimerRef.current);
      draftTimerRef.current = null;
    }
  }, []);

  const clearDraft = useCallback(() => {
    clearDraftTimer();
    clearDraftInStorage(draftStorage);
  }, [clearDraftTimer, draftStorage]);

  const loadDraft = <T,>(): T | null => {
    if (!policy.preserveDraft) return null;
    const maxAgeMs = policy.hardCeilingHours > 0 ? policy.hardCeilingHours * HOUR_MS : -1;
    return readDraft<T>(draftStorage, { now: now(), maxAgeMs })?.form ?? null;
  };

  useEffect(() => clearDraftTimer, [clearDraftTimer]);

  return {
    phase,
    reason,
    deadlineAt,
    staySignedIn,
    signOutNow: () => finish('idle'),
    saveDraft,
    loadDraft,
    clearDraft,
  };
}