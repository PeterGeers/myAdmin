/**
 * Session policy — the single source of truth for the client-side idle policy.
 *
 * Phase 0 locked these values (`.kiro/specs/Common/_archive/app-session-idle/design.md` §0):
 * idle 60 min · warn 5 min · hard ceiling 24 h · 15 s check · road route draft-preserved.
 *
 * Why this does NOT fail fast like `appEnv.ts`: `VITE_APP_ENV` selects the environment, so a
 * missing value must stop the app. These are *tuning* knobs — a missing or malformed value must
 * fall back to the default and leave the SPA usable (design §0 D0.4).
 *
 * @module config/sessionPolicy
 */

/** Tuning values for the idle component. All durations are whole units (minutes/hours/seconds). */
export interface SessionPolicy {
  /** Minutes without activity before sign-out (R2.3). */
  idleMinutes: number;
  /** Minutes before the deadline at which the warning opens; `0` disables the dialog (R3.6). */
  warnMinutes: number;
  /** Maximum session age in hours; `0` disables the ceiling (R6.3). */
  hardCeilingHours: number;
  /** How often the monitor re-evaluates; must stay <= 30 to satisfy R2.5. */
  checkIntervalSeconds: number;
  /** Keep the road-route draft across a re-authentication (R4.2). */
  preserveDraft: boolean;
}

/** The locked defaults. Exported so tests and callers never re-declare the numbers. */
export const SESSION_POLICY_DEFAULTS: SessionPolicy = {
  idleMinutes: 60,
  warnMinutes: 5,
  hardCeilingHours: 24,
  checkIntervalSeconds: 15,
  preserveDraft: false,
};

/** R2.5: the monitor must evaluate at least every 30 seconds. */
export const MAX_CHECK_INTERVAL_SECONDS = 30;

/** Minimal env shape — `import.meta.env`, a plain object in tests, anything else. */
export type EnvLike = Record<string, unknown>;

/**
 * Per-page overrides, keyed by the page ids `App.tsx` / `appPages.tsx` already use.
 *
 * The road route keeps the SAME threshold (a phone is the likeliest shared device) and only
 * enables draft preservation, so the driver's cost is "sign in again", not "retype the trip".
 */
export const PAGE_POLICY_OVERRIDES: Record<string, Partial<SessionPolicy>> = {
  'zzp-trip-quick': { preserveDraft: true },
};

const DIGITS_ONLY = /^\d+$/;

function readString(env: EnvLike, key: string): string | undefined {
  const raw = env[key];
  if (typeof raw !== 'string') return undefined;
  const trimmed = raw.trim();
  return trimmed === '' ? undefined : trimmed;
}

/** Parse a non-negative integer from the env; anything else yields `fallback`. */
function readInt(env: EnvLike, key: string, fallback: number, min: number): number {
  const raw = readString(env, key);
  if (raw === undefined || !DIGITS_ONLY.test(raw)) return fallback;
  const value = Number(raw);
  return Number.isFinite(value) && value >= min ? value : fallback;
}

/**
 * Build a policy from an env-like object without throwing (design §0 D0.4).
 *
 * `warnMinutes` is clamped to `idleMinutes`: a warn lead longer than the threshold would open the
 * dialog on mount, which is not a useful warning. The check interval is not env-driven — it is
 * locked at 15 s (D0.1d) and clamped to the R2.5 ceiling if that ever changes.
 */
export function readPolicyFromEnv(env: EnvLike): SessionPolicy {
  const idleMinutes = readInt(env, 'VITE_IDLE_TIMEOUT_MINUTES', SESSION_POLICY_DEFAULTS.idleMinutes, 1);
  const warnRaw = readInt(env, 'VITE_IDLE_WARN_MINUTES', SESSION_POLICY_DEFAULTS.warnMinutes, 0);
  const hardCeilingHours = readInt(
    env,
    'VITE_SESSION_CEILING_HOURS',
    SESSION_POLICY_DEFAULTS.hardCeilingHours,
    0,
  );
  const checkIntervalSeconds = Math.min(
    SESSION_POLICY_DEFAULTS.checkIntervalSeconds,
    MAX_CHECK_INTERVAL_SECONDS,
  );

  return {
    idleMinutes,
    warnMinutes: Math.min(warnRaw, idleMinutes),
    hardCeilingHours,
    checkIntervalSeconds,
    preserveDraft: SESSION_POLICY_DEFAULTS.preserveDraft,
  };
}

/** The policy the app runs on: env overrides on top of the locked defaults. */
export const DEFAULT_SESSION_POLICY: SessionPolicy = readPolicyFromEnv(
  import.meta.env as unknown as EnvLike,
);

/**
 * Resolve the policy for a page id, merging its override (if any) onto a base policy.
 *
 * A `null`/unknown page id returns the base policy unchanged, so a new page inherits the
 * defaults instead of silently gaining behaviour.
 */
export function resolvePolicy(
  pageId: string | null | undefined,
  base: SessionPolicy = DEFAULT_SESSION_POLICY,
): SessionPolicy {
  if (!pageId) return { ...base };
  const override = Object.prototype.hasOwnProperty.call(PAGE_POLICY_OVERRIDES, pageId)
    ? PAGE_POLICY_OVERRIDES[pageId]
    : undefined;
  return override ? { ...base, ...override } : { ...base };
}