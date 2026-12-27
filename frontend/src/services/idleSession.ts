/**
 * Idle-session decisions — pure functions plus storage adapters.
 *
 * Everything in this module is deterministic: no `Date.now()`, no `window`, no ambient storage.
 * Callers pass `now` and a `StorageLike`, which keeps the component testable with fake timers and
 * makes every requirement in `.kiro/specs/Common/_archive/app-session-idle/requirements.md` (R1, R2, R6, R7,
 * R9) verifiable without React.
 *
 * Storage failures are swallowed by design: a full or disabled `localStorage` must degrade to "no
 * persistence", never to a crashed app (R1.7, R7.5).
 *
 * @module services/idleSession
 */

import type { SessionPolicy } from '../config/sessionPolicy';

export const MINUTE_MS = 60_000;
export const HOUR_MS = 3_600_000;

/** Namespaced, versioned keys (R7.1). Bumping `.v1` deliberately invalidates old marks. */
export const SESSION_MARK_KEYS = {
  lastActivityAt: 'myadmin.auth.lastActivityAt.v1',
  sessionStartedAt: 'myadmin.auth.sessionStartedAt.v1',
  sub: 'myadmin.auth.sub.v1',
} as const;

/** Road-route draft, `sessionStorage` only — one tab, one trip (R4.3). */
export const DRAFT_KEY = 'myadmin.draft.zzpTripQuick.v1';

/** The subset of the Web Storage API this module needs. */
export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** Persisted session state, bound to one Cognito user (R1.6). */
export interface SessionMarks {
  sub: string;
  lastActivityAt: number;
  sessionStartedAt: number;
}

export type SessionReason = 'idle' | 'ceiling';

export type SessionDecision =
  | { kind: 'ok' }
  | { kind: 'warn'; reason: SessionReason; remainingMs: number }
  | { kind: 'expire'; reason: SessionReason };

/** An in-memory `StorageLike`, used for tests and as the fallback when storage is unavailable. */
export function createMemoryStorage(seed: Record<string, string> = {}): StorageLike {
  const data = new Map<string, string>(Object.entries(seed));
  return {
    getItem: (key: string): string | null => data.get(key) ?? null,
    setItem: (key: string, value: string): void => {
      data.set(key, value);
    },
    removeItem: (key: string): void => {
      data.delete(key);
    },
  };
}

/**
 * Return a usable `StorageLike`, or an in-memory one when the browser refuses access
 * (private mode, disabled cookies, quota already exceeded).
 *
 * The probe write/remove catches the "present but unusable" case that a plain `typeof` check
 * misses.
 */
export function createResilientStorage(
  getStorage: () => Storage | undefined = () =>
    typeof window === 'undefined' ? undefined : window.localStorage,
): StorageLike {
  try {
    const storage = getStorage();
    if (storage) {
      const probe = '__myadmin_storage_probe__';
      storage.setItem(probe, '1');
      storage.removeItem(probe);
      return storage;
    }
  } catch {
    // Fall through to the in-memory implementation.
  }
  return createMemoryStorage();
}

function readValue(storage: StorageLike, key: string): string | null {
  try {
    return storage.getItem(key);
  } catch {
    return null;
  }
}

function writeValue(storage: StorageLike, key: string, value: string): void {
  try {
    storage.setItem(key, value);
  } catch {
    // Persistence is best-effort (R1.7, R7.5).
  }
}

function removeValue(storage: StorageLike, key: string): void {
  try {
    storage.removeItem(key);
  } catch {
    // Ignore: nothing to recover from.
  }
}

function toTimestamp(raw: string | null): number | null {
  if (raw === null) return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

/** Marks for a session that starts now (R1.5 branch). */
export function seedMarks(now: number, sub: string): SessionMarks {
  return { sub, lastActivityAt: now, sessionStartedAt: now };
}

/**
 * Record activity at `now`.
 *
 * Both timestamps are clamped forward-only-safe: a backwards clock jump (NTP correction, manual
 * change) must not leave `lastActivityAt` in the future, which would freeze the countdown until
 * real time caught up (R9.3).
 */
export function recordActivity(marks: SessionMarks, now: number): SessionMarks {
  return {
    sub: marks.sub,
    sessionStartedAt: Math.min(marks.sessionStartedAt, now),
    lastActivityAt: now,
  };
}

/**
 * Read marks for the current user, or `null` when they are absent, unparsable, or belong to a
 * different Cognito `sub` (R1.5, R1.6, R1.7).
 */
export function readMarks(storage: StorageLike, currentSub: string): SessionMarks | null {
  if (!currentSub) return null;

  const storedSub = readValue(storage, SESSION_MARK_KEYS.sub);
  if (storedSub !== currentSub) return null;

  const lastActivityAt = toTimestamp(readValue(storage, SESSION_MARK_KEYS.lastActivityAt));
  const sessionStartedAt = toTimestamp(readValue(storage, SESSION_MARK_KEYS.sessionStartedAt));
  if (lastActivityAt === null || sessionStartedAt === null) return null;

  const last = Math.max(0, lastActivityAt);
  return {
    sub: currentSub,
    lastActivityAt: last,
    // Defensive normalisation: a stored start later than the last activity cannot be true.
    sessionStartedAt: Math.min(Math.max(0, sessionStartedAt), last),
  };
}

export function writeMarks(storage: StorageLike, marks: SessionMarks): void {
  writeValue(storage, SESSION_MARK_KEYS.sub, marks.sub);
  writeValue(storage, SESSION_MARK_KEYS.lastActivityAt, String(marks.lastActivityAt));
  writeValue(storage, SESSION_MARK_KEYS.sessionStartedAt, String(marks.sessionStartedAt));
}

export function clearMarks(storage: StorageLike): void {
  removeValue(storage, SESSION_MARK_KEYS.sub);
  removeValue(storage, SESSION_MARK_KEYS.lastActivityAt);
  removeValue(storage, SESSION_MARK_KEYS.sessionStartedAt);
}

/**
 * Decide what the monitor should do at `now` (R2.2, R2.3, R3.1, R6.1–R6.4).
 *
 * Order of precedence:
 * 1. an expired ceiling or idle deadline wins — the nearer deadline decides the `reason`;
 * 2. otherwise, if a warning is configured and the nearest remaining time is within the warn lead,
 *    `warn`;
 * 3. otherwise `ok`.
 *
 * Timestamps are clamped to `now`, so a backwards clock jump yields "0 elapsed" instead of a
 * negative elapsed time that would delay the logout indefinitely (R9.3).
 */
export function evaluateSession(
  now: number,
  marks: SessionMarks,
  policy: SessionPolicy,
): SessionDecision {
  const lastActivityAt = Math.min(marks.lastActivityAt, now);
  const sessionStartedAt = Math.min(marks.sessionStartedAt, lastActivityAt);

  const idleDeadline = lastActivityAt + Math.max(0, policy.idleMinutes) * MINUTE_MS;
  const ceilingMs =
    policy.hardCeilingHours > 0 ? policy.hardCeilingHours * HOUR_MS : Number.POSITIVE_INFINITY;
  const ceilingDeadline = sessionStartedAt + ceilingMs;

  const candidates: Array<{ reason: SessionReason; at: number }> = [
    { reason: 'idle', at: idleDeadline },
    { reason: 'ceiling', at: ceilingDeadline },
  ];
  const deadlines = candidates
    .filter((deadline) => Number.isFinite(deadline.at) && now >= deadline.at)
    // Nearest first; on an exact tie the idle deadline wins (deterministic, testable).
    .sort((a, b) => a.at - b.at || (a.reason === 'idle' ? -1 : 1));

  const expired = deadlines.length > 0 ? deadlines[0] : undefined;
  if (expired) return { kind: 'expire', reason: expired.reason };

  const warnMs = Math.max(0, policy.warnMinutes) * MINUTE_MS;
  if (warnMs > 0) {
    const remainingIdle = idleDeadline - now;
    const remainingCeiling = ceilingDeadline - now;
    const nearest =
      remainingCeiling < remainingIdle
        ? { reason: 'ceiling' as const, remainingMs: remainingCeiling }
        : { reason: 'idle' as const, remainingMs: remainingIdle };
    if (nearest.remainingMs <= warnMs) return { kind: 'warn', ...nearest };
  }

  return { kind: 'ok' };
}

/**
 * Format a remaining duration for the warning dialog: `m:ss` under an hour, `h:mm:ss` above it.
 * Rounds up, so the dialog never shows `0:00` while time remains.
 */
export function formatRemaining(ms: number): string {
  const totalSeconds = Math.max(0, Math.ceil(ms / 1000));
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  const pad = (value: number): string => String(value).padStart(2, '0');
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(seconds)}` : `${minutes}:${pad(seconds)}`;
}

/** A draft of the road-route form, tagged with when it was saved (R4.3). */
export interface SessionDraft<T> {
  savedAt: number;
  form: T;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/**
 * Read the road-route draft, or `null` when absent, malformed, or older than `maxAgeMs`
 * (so a draft cannot resurface days later and be mistaken for current input).
 */
export function readDraft<T>(
  storage: StorageLike,
  options: { now: number; maxAgeMs: number },
): SessionDraft<T> | null {
  const raw = readValue(storage, DRAFT_KEY);
  if (raw === null) return null;

  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed)) return null;
    const { savedAt, form } = parsed;
    if (typeof savedAt !== 'number' || !Number.isFinite(savedAt)) return null;
    if (form === undefined) return null;
    if (options.maxAgeMs >= 0 && options.now - savedAt > options.maxAgeMs) return null;
    return { savedAt, form: form as T };
  } catch {
    return null;
  }
}

export function writeDraft<T>(storage: StorageLike, draft: SessionDraft<T>): void {
  try {
    writeValue(storage, DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // A form with a cyclic reference cannot be persisted; the page still works.
  }
}

export function clearDraft(storage: StorageLike): void {
  removeValue(storage, DRAFT_KEY);
}