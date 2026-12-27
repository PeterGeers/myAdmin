/**
 * Auth-namespace i18n parity (steering 33).
 *
 * Task 2.4 of `Common/cognito-token-hardening`: the login copy is passwordless
 * (passkey + email code: `login.emailCode*`, `login.offerPasskey*`,
 * `login.passkeyStronger`, `login.passkeyUnsupported`). This test asserts nl and en carry EXACTLY the same
 * key set under the `auth` namespace — no orphan key on either side — so a missing
 * translation fails here instead of rendering a raw key at runtime.
 */

import en from '../locales/en/auth.json';
import nl from '../locales/nl/auth.json';

type Dict = Record<string, unknown>;

/** Recursively collect the dot-path of every key (objects and leaves). */
function keyPaths(obj: Dict, prefix = ''): string[] {
  return Object.keys(obj)
    .sort()
    .flatMap((k) => {
      const path = prefix ? `${prefix}.${k}` : k;
      const value = obj[k];
      if (value && typeof value === 'object' && !Array.isArray(value)) {
        return [path, ...keyPaths(value as Dict, path)];
      }
      return [path];
    });
}

const PASSKEY_LOGIN_KEYS = [
  'login.signInWithPasskey',
  'login.emailCodeButton',
  'login.emailCodeHint',
  'login.emailCodeAction',
  'login.emailCodeTitle',
  'login.emailCodeLabel',
  'login.emailCodeVerify',
  'login.emailCodeResend',
  'login.offerPasskeyTitle',
  'login.offerPasskeyCreate',
  'login.offerPasskeySkip',
  'login.passkeyStronger',
  'login.passkeyUsePhone',
  'login.passkeyUnsupported',
  'login.sharedDeviceLabel',
  'login.backToLogin',
];

describe('auth i18n: EN/NL key parity (task 2.4)', () => {
  it('nl and en expose exactly the same auth key set', () => {
    expect(keyPaths(nl as Dict)).toEqual(keyPaths(en as Dict));
  });

  it('the passkey-first login keys are present and non-empty in both languages', () => {
    for (const lang of [en as Dict, nl as Dict]) {
      for (const key of PASSKEY_LOGIN_KEYS) {
        const value = key
          .split('.')
          .reduce<unknown>(
            (acc, part) => (acc && typeof acc === 'object' ? (acc as Dict)[part] : undefined),
            lang,
          );
        expect(typeof value).toBe('string');
        expect((value as string).trim().length).toBeGreaterThan(0);
      }
    }
  });
});
