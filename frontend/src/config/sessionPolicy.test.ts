/**
 * Tests for the session policy (src/config/sessionPolicy.ts).
 *
 * Covers the Phase 0 locked decisions (design §0): defaults, env overrides that never throw
 * (D0.4), warn clamping, the R2.5 check-interval ceiling, and the road-route override (D0.2).
 *
 * `DEFAULT_SESSION_POLICY` is built from the ambient `import.meta.env`, so these tests assert
 * invariants on it rather than absolute values — a QA run with `VITE_IDLE_TIMEOUT_MINUTES=2` in
 * `.env.local` must not turn this suite red.
 */

import { describe, expect, it } from 'vitest';
import {
  DEFAULT_SESSION_POLICY,
  MAX_CHECK_INTERVAL_SECONDS,
  PAGE_POLICY_OVERRIDES,
  SESSION_POLICY_DEFAULTS,
  readPolicyFromEnv,
  resolvePolicy,
} from './sessionPolicy';

describe('readPolicyFromEnv', () => {
  it('returns the locked defaults for an empty env', () => {
    expect(readPolicyFromEnv({})).toStrictEqual(SESSION_POLICY_DEFAULTS);
  });

  it('reads the three knobs from string values', () => {
    const policy = readPolicyFromEnv({
      VITE_IDLE_TIMEOUT_MINUTES: '90',
      VITE_IDLE_WARN_MINUTES: '10',
      VITE_SESSION_CEILING_HOURS: '12',
    });
    expect(policy.idleMinutes).toBe(90);
    expect(policy.warnMinutes).toBe(10);
    expect(policy.hardCeilingHours).toBe(12);
  });

  it('accepts 0 to disable the warning and the ceiling', () => {
    const policy = readPolicyFromEnv({
      VITE_IDLE_WARN_MINUTES: '0',
      VITE_SESSION_CEILING_HOURS: '0',
    });
    expect(policy.warnMinutes).toBe(0);
    expect(policy.hardCeilingHours).toBe(0);
  });

  it('falls back to the default for malformed, negative or zero idle values', () => {
    for (const bad of ['0', '-5', 'abc', '1.5', '', '   ', '60m', 'NaN']) {
      expect(readPolicyFromEnv({ VITE_IDLE_TIMEOUT_MINUTES: bad }).idleMinutes).toBe(
        SESSION_POLICY_DEFAULTS.idleMinutes,
      );
    }
  });

  it('falls back when a value is not a string (number/boolean/null in env)', () => {
    const policy = readPolicyFromEnv({
      VITE_IDLE_TIMEOUT_MINUTES: 90,
      VITE_IDLE_WARN_MINUTES: true,
      VITE_SESSION_CEILING_HOURS: null,
    });
    expect(policy.idleMinutes).toBe(SESSION_POLICY_DEFAULTS.idleMinutes);
    expect(policy.warnMinutes).toBe(SESSION_POLICY_DEFAULTS.warnMinutes);
    expect(policy.hardCeilingHours).toBe(SESSION_POLICY_DEFAULTS.hardCeilingHours);
  });

  it('clamps the warn lead to the idle threshold', () => {
    const policy = readPolicyFromEnv({
      VITE_IDLE_TIMEOUT_MINUTES: '30',
      VITE_IDLE_WARN_MINUTES: '90',
    });
    expect(policy.idleMinutes).toBe(30);
    expect(policy.warnMinutes).toBe(30);
  });

  it('never lets the check interval exceed the R2.5 ceiling', () => {
    expect(readPolicyFromEnv({}).checkIntervalSeconds).toBeLessThanOrEqual(
      MAX_CHECK_INTERVAL_SECONDS,
    );
    expect(MAX_CHECK_INTERVAL_SECONDS).toBe(30);
  });

  it('keeps draft preservation off by default', () => {
    expect(readPolicyFromEnv({}).preserveDraft).toBe(false);
  });
});

describe('DEFAULT_SESSION_POLICY', () => {
  it('holds the documented invariants regardless of ambient env', () => {
    expect(DEFAULT_SESSION_POLICY.idleMinutes).toBeGreaterThanOrEqual(1);
    expect(DEFAULT_SESSION_POLICY.warnMinutes).toBeGreaterThanOrEqual(0);
    expect(DEFAULT_SESSION_POLICY.warnMinutes).toBeLessThanOrEqual(
      DEFAULT_SESSION_POLICY.idleMinutes,
    );
    expect(DEFAULT_SESSION_POLICY.hardCeilingHours).toBeGreaterThanOrEqual(0);
    expect(DEFAULT_SESSION_POLICY.checkIntervalSeconds).toBeLessThanOrEqual(
      MAX_CHECK_INTERVAL_SECONDS,
    );
    expect(DEFAULT_SESSION_POLICY.preserveDraft).toBe(false);
  });
});

describe('resolvePolicy', () => {
  it('returns the base policy for a null or unknown page id', () => {
    expect(resolvePolicy(null)).toStrictEqual(DEFAULT_SESSION_POLICY);
    expect(resolvePolicy(undefined)).toStrictEqual(DEFAULT_SESSION_POLICY);
    expect(resolvePolicy('menu')).toStrictEqual(DEFAULT_SESSION_POLICY);
  });

  it('enables draft preservation on the road route and nothing else', () => {
    const road = resolvePolicy('zzp-trip-quick');
    expect(road.preserveDraft).toBe(true);
    // D0.2: the threshold stays the same — the road route is NOT an exemption.
    expect(road.idleMinutes).toBe(DEFAULT_SESSION_POLICY.idleMinutes);
    expect(road.hardCeilingHours).toBe(DEFAULT_SESSION_POLICY.hardCeilingHours);
    expect(Object.keys(PAGE_POLICY_OVERRIDES)).toStrictEqual(['zzp-trip-quick']);
  });

  it('does not mutate the base policy', () => {
    const base = { ...SESSION_POLICY_DEFAULTS };
    resolvePolicy('zzp-trip-quick', base);
    expect(base).toStrictEqual(SESSION_POLICY_DEFAULTS);
  });

  it('accepts an explicit base policy (used by tests and future per-tenant policy)', () => {
    const base = { ...SESSION_POLICY_DEFAULTS, idleMinutes: 15 };
    expect(resolvePolicy('zzp-trip-quick', base)).toStrictEqual({
      ...base,
      preserveDraft: true,
    });
  });
});