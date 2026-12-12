/**
 * Tests for the idle-session decision layer (src/services/idleSession.ts).
 *
 * Pure functions with injected clock + storage, so every case is deterministic — no fake timers
 * needed here (the hook owns timers in Phase 2). Maps to requirements R1, R2, R3.1, R6, R7, R9.
 */

import { describe, expect, it } from 'vitest';
import fc from 'fast-check';
import type { SessionPolicy } from '../../config/sessionPolicy';
import { SESSION_POLICY_DEFAULTS } from '../../config/sessionPolicy';
import {
  DRAFT_KEY,
  HOUR_MS,
  MINUTE_MS,
  SESSION_MARK_KEYS,
  clearDraft,
  clearMarks,
  createMemoryStorage,
  createResilientStorage,
  evaluateSession,
  formatRemaining,
  readDraft,
  readMarks,
  recordActivity,
  seedMarks,
  writeDraft,
  writeMarks,
  type StorageLike,
} from '../idleSession';

const T0 = 1_700_000_000_000;
const SUB = 'user-123';

const policy = (over: Partial<SessionPolicy> = {}): SessionPolicy => ({
  ...SESSION_POLICY_DEFAULTS,
  ...over,
});

describe('marks', () => {
  it('seeds last activity and session start at the same instant', () => {
    expect(seedMarks(T0, SUB)).toStrictEqual({
      sub: SUB,
      lastActivityAt: T0,
      sessionStartedAt: T0,
    });
  });

  it('round-trips through storage', () => {
    const storage = createMemoryStorage();
    const marks = seedMarks(T0, SUB);
    writeMarks(storage, marks);
    expect(readMarks(storage, SUB)).toStrictEqual(marks);
  });

  it('returns null when nothing is stored', () => {
    expect(readMarks(createMemoryStorage(), SUB)).toBeNull();
  });

  it('returns null for a different user (R1.6)', () => {
    const storage = createMemoryStorage();
    writeMarks(storage, seedMarks(T0, SUB));
    expect(readMarks(storage, 'someone-else')).toBeNull();
  });

  it('returns null for an empty current sub', () => {
    const storage = createMemoryStorage();
    writeMarks(storage, seedMarks(T0, SUB));
    expect(readMarks(storage, '')).toBeNull();
  });

  it('returns null for unparsable timestamps (R1.7)', () => {
    const storage = createMemoryStorage({
      [SESSION_MARK_KEYS.sub]: SUB,
      [SESSION_MARK_KEYS.lastActivityAt]: 'not-a-number',
      [SESSION_MARK_KEYS.sessionStartedAt]: String(T0),
    });
    expect(readMarks(storage, SUB)).toBeNull();
  });

  it('normalises a stored session start later than the last activity', () => {
    const storage = createMemoryStorage({
      [SESSION_MARK_KEYS.sub]: SUB,
      [SESSION_MARK_KEYS.lastActivityAt]: '1000',
      [SESSION_MARK_KEYS.sessionStartedAt]: '5000',
    });
    expect(readMarks(storage, SUB)).toStrictEqual({
      sub: SUB,
      lastActivityAt: 1000,
      sessionStartedAt: 1000,
    });
  });

  it('clears every mark key', () => {
    const storage = createMemoryStorage();
    writeMarks(storage, seedMarks(T0, SUB));
    clearMarks(storage);
    expect(readMarks(storage, SUB)).toBeNull();
    expect(storage.getItem(SESSION_MARK_KEYS.lastActivityAt)).toBeNull();
  });

  it('advances last activity', () => {
    const marks = seedMarks(T0, SUB);
    expect(recordActivity(marks, T0 + 5 * MINUTE_MS).lastActivityAt).toBe(T0 + 5 * MINUTE_MS);
  });

  it('clamps a backwards clock instead of leaving a future timestamp (R9.3)', () => {
    const marks = { sub: SUB, sessionStartedAt: T0, lastActivityAt: T0 + 10 * MINUTE_MS };
    const moved = recordActivity(marks, T0 + 5 * MINUTE_MS);
    expect(moved.lastActivityAt).toBe(T0 + 5 * MINUTE_MS);
    expect(moved.sessionStartedAt).toBe(T0);
  });
});

describe('evaluateSession — idle threshold', () => {
  it('is ok well before the threshold', () => {
    const marks = seedMarks(T0, SUB);
    expect(evaluateSession(T0 + 50 * MINUTE_MS, marks, policy())).toStrictEqual({ kind: 'ok' });
  });

  it('warns exactly at threshold minus the warn lead', () => {
    const marks = seedMarks(T0, SUB);
    expect(evaluateSession(T0 + 54 * MINUTE_MS, marks, policy())).toStrictEqual({ kind: 'ok' });
    expect(evaluateSession(T0 + 55 * MINUTE_MS, marks, policy())).toStrictEqual({
      kind: 'warn',
      reason: 'idle',
      remainingMs: 5 * MINUTE_MS,
    });
  });

  it('expires at the threshold', () => {
    const marks = seedMarks(T0, SUB);
    expect(evaluateSession(T0 + 60 * MINUTE_MS, marks, policy())).toStrictEqual({
      kind: 'expire',
      reason: 'idle',
    });
  });

  it('never warns when the warn lead is 0 (R3.6)', () => {
    const marks = seedMarks(T0, SUB);
    expect(evaluateSession(T0 + 59 * MINUTE_MS, marks, policy({ warnMinutes: 0 }))).toStrictEqual({
      kind: 'ok',
    });
  });

  it('is unaffected by a backwards clock jump (R9.3)', () => {
    const marks = seedMarks(T0, SUB);
    expect(evaluateSession(T0 - HOUR_MS, marks, policy())).toStrictEqual({ kind: 'ok' });
  });
});

describe('evaluateSession — hard ceiling', () => {
  it('expires at the ceiling even while the user is active', () => {
    const marks = { sub: SUB, sessionStartedAt: T0, lastActivityAt: T0 + 50 * MINUTE_MS };
    const ceilingPolicy = policy({ hardCeilingHours: 1, warnMinutes: 0 });
    expect(evaluateSession(T0 + 50 * MINUTE_MS, marks, ceilingPolicy)).toStrictEqual({ kind: 'ok' });
    expect(evaluateSession(T0 + 60 * MINUTE_MS, marks, ceilingPolicy)).toStrictEqual({
      kind: 'expire',
      reason: 'ceiling',
    });
  });

  it('names the ceiling as the reason when it is the nearer deadline', () => {
    const marks = { sub: SUB, sessionStartedAt: T0, lastActivityAt: T0 + 30 * MINUTE_MS };
    expect(evaluateSession(T0 + 55 * MINUTE_MS, marks, policy({ hardCeilingHours: 1 }))).toStrictEqual(
      { kind: 'warn', reason: 'ceiling', remainingMs: 5 * MINUTE_MS },
    );
  });

  it('is fully disabled when the ceiling is 0 (R6.3)', () => {
    const now = T0 + 100 * HOUR_MS;
    const marks = { sub: SUB, sessionStartedAt: T0, lastActivityAt: now };
    expect(evaluateSession(now, marks, policy({ hardCeilingHours: 0, warnMinutes: 0 }))).toStrictEqual(
      { kind: 'ok' },
    );
  });
});

describe('evaluateSession — precedence', () => {
  it('prefers the idle deadline on an exact tie (deterministic)', () => {
    const marks = seedMarks(T0, SUB);
    const both = policy({ idleMinutes: 60, hardCeilingHours: 1, warnMinutes: 0 });
    expect(evaluateSession(T0 + 60 * MINUTE_MS, marks, both)).toStrictEqual({
      kind: 'expire',
      reason: 'idle',
    });
  });

  it('prefers the earlier deadline when both have passed', () => {
    const marks = { sub: SUB, sessionStartedAt: T0, lastActivityAt: T0 + 55 * MINUTE_MS };
    // idle expires at T0+115m, ceiling at T0+60m; at T0+120m the ceiling passed first.
    expect(evaluateSession(T0 + 120 * MINUTE_MS, marks, policy({ hardCeilingHours: 1 }))).toStrictEqual(
      { kind: 'expire', reason: 'ceiling' },
    );
  });

  it('treats a negative idle threshold defensively (no NaN)', () => {
    expect(evaluateSession(T0, seedMarks(T0, SUB), policy({ idleMinutes: -5 }))).toStrictEqual({
      kind: 'expire',
      reason: 'idle',
    });
  });
});

describe('formatRemaining', () => {
  it('formats sub-hour durations as m:ss', () => {
    expect(formatRemaining(0)).toBe('0:00');
    expect(formatRemaining(1)).toBe('0:01');
    expect(formatRemaining(59_000)).toBe('0:59');
    expect(formatRemaining(60_000)).toBe('1:00');
    expect(formatRemaining(5 * MINUTE_MS)).toBe('5:00');
  });

  it('switches to h:mm:ss at an hour and above', () => {
    expect(formatRemaining(3_599_000)).toBe('59:59');
    expect(formatRemaining(HOUR_MS)).toBe('1:00:00');
    expect(formatRemaining(24 * HOUR_MS - 1000)).toBe('23:59:59');
  });

  it('never shows a negative clock', () => {
    expect(formatRemaining(-5_000)).toBe('0:00');
  });
});

describe('draft', () => {
  const draft = { savedAt: T0, form: { startKm: '1000', endKm: '1012' } };

  it('round-trips a draft', () => {
    const storage = createMemoryStorage();
    writeDraft(storage, draft);
    expect(readDraft<typeof draft.form>(storage, { now: T0 + MINUTE_MS, maxAgeMs: HOUR_MS })).toStrictEqual(
      draft,
    );
  });

  it('returns null when there is no draft', () => {
    expect(readDraft(createMemoryStorage(), { now: T0, maxAgeMs: HOUR_MS })).toBeNull();
  });

  it('returns null for a draft older than the ceiling', () => {
    const storage = createMemoryStorage();
    writeDraft(storage, draft);
    expect(readDraft(storage, { now: T0 + HOUR_MS + 1, maxAgeMs: HOUR_MS })).toBeNull();
  });

  it('treats a negative maxAge as "no age limit"', () => {
    const storage = createMemoryStorage();
    writeDraft(storage, draft);
    expect(readDraft(storage, { now: T0 + 10 * HOUR_MS, maxAgeMs: -1 })).toStrictEqual(draft);
  });

  it('returns null for malformed stored JSON', () => {
    const storage = createMemoryStorage({ [DRAFT_KEY]: '{not json' });
    expect(readDraft(storage, { now: T0, maxAgeMs: HOUR_MS })).toBeNull();
  });

  it('returns null when the saved shape is wrong', () => {
    for (const bad of ['{"savedAt":1}', '{"form":{}}', '{"savedAt":"x","form":{}}', '[]', 'null']) {
      const storage = createMemoryStorage({ [DRAFT_KEY]: bad });
      expect(readDraft(storage, { now: T0, maxAgeMs: HOUR_MS })).toBeNull();
    }
  });

  it('clears the draft', () => {
    const storage = createMemoryStorage();
    writeDraft(storage, draft);
    clearDraft(storage);
    expect(storage.getItem(DRAFT_KEY)).toBeNull();
  });

  it('does not throw on an unserialisable form (cyclic)', () => {
    const storage = createMemoryStorage();
    const cyclic: Record<string, unknown> = {};
    cyclic.self = cyclic;
    expect(() => writeDraft(storage, { savedAt: T0, form: cyclic })).not.toThrow();
    expect(readDraft(storage, { now: T0, maxAgeMs: HOUR_MS })).toBeNull();
  });
});

describe('property: the idle decision is total and monotonic (R9)', () => {
  it(
    'never expires before the threshold and always expires at or after it',
    () => {
      fc.assert(
        fc.property(
          fc.integer({ min: 1, max: 600 }),
          fc.integer({ min: 0, max: 1200 }),
          (idleMinutes, elapsedMinutes) => {
            const marks = seedMarks(T0, SUB);
            const p = policy({ idleMinutes, warnMinutes: 0, hardCeilingHours: 0 });
            const decision = evaluateSession(T0 + elapsedMinutes * MINUTE_MS, marks, p);
            expect(decision.kind).toBe(elapsedMinutes < idleMinutes ? 'ok' : 'expire');
          },
        ),
        { numRuns: 150 },
      );
    },
    30_000,
  );

  it(
    'never expires when the clock is behind the recorded activity',
    () => {
      fc.assert(
        fc.property(
          fc.integer({ min: 1, max: 100_000 }),
          fc.integer({ min: 1, max: 600 }),
          (minutesInThePast, idleMinutes) => {
            const marks = seedMarks(T0, SUB);
            const p = policy({ idleMinutes, warnMinutes: 0, hardCeilingHours: 0 });
            expect(evaluateSession(T0 - minutesInThePast * MINUTE_MS, marks, p).kind).toBe('ok');
          },
        ),
        { numRuns: 150 },
      );
    },
    30_000,
  );

  it(
    'a warned session still expires within the warn lead',
    () => {
      fc.assert(
        fc.property(fc.integer({ min: 1, max: 120 }), (idleMinutes) => {
          const marks = seedMarks(T0, SUB);
          const p = policy({ idleMinutes, warnMinutes: 1, hardCeilingHours: 0 });
          const decision = evaluateSession(T0 + (idleMinutes - 1) * MINUTE_MS, marks, p);
          expect(decision).toStrictEqual({
            kind: 'warn',
            reason: 'idle',
            remainingMs: MINUTE_MS,
          });
        }),
        { numRuns: 100 },
      );
    },
    30_000,
  );
});

describe('storage resilience (R1.7, R7.5)', () => {
  const throwingStorage: StorageLike = {
    getItem: () => {
      throw new Error('storage blocked');
    },
    setItem: () => {
      throw new Error('storage blocked');
    },
    removeItem: () => {
      throw new Error('storage blocked');
    },
  };

  it('degrades reads to null and writes to no-ops instead of throwing', () => {
    expect(() => writeMarks(throwingStorage, seedMarks(T0, SUB))).not.toThrow();
    expect(readMarks(throwingStorage, SUB)).toBeNull();
    expect(() => clearMarks(throwingStorage)).not.toThrow();
    expect(() => writeDraft(throwingStorage, { savedAt: T0, form: {} })).not.toThrow();
    expect(readDraft(throwingStorage, { now: T0, maxAgeMs: HOUR_MS })).toBeNull();
    expect(() => clearDraft(throwingStorage)).not.toThrow();
  });

  it('falls back to memory when the storage getter throws (private mode)', () => {
    const storage = createResilientStorage(() => {
      throw new Error('access denied');
    });
    writeMarks(storage, seedMarks(T0, SUB));
    expect(readMarks(storage, SUB)?.lastActivityAt).toBe(T0);
  });

  it('falls back to memory when the storage rejects a probe write (quota)', () => {
    const storage = createResilientStorage(() => throwingStorage as unknown as Storage);
    writeMarks(storage, seedMarks(T0, SUB));
    expect(readMarks(storage, SUB)?.lastActivityAt).toBe(T0);
  });

  it('returns the real storage when it is usable', () => {
    const backing = createMemoryStorage();
    const storage = createResilientStorage(() => backing as unknown as Storage);
    expect(storage).toBe(backing);
  });

  it('falls back to memory when no storage exists (SSR)', () => {
    const storage = createResilientStorage(() => undefined);
    writeMarks(storage, seedMarks(T0, SUB));
    expect(readMarks(storage, SUB)?.lastActivityAt).toBe(T0);
  });
});