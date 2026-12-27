/**
 * Shared-device (public-computer) session mode — spec
 * `Common/cognito-token-hardening` task 4.1 (REQ6.1).
 *
 * When enabled for a tab, Amplify's Cognito token storage is switched from
 * `localStorage` (the default, which survives tab close and browser restart) to
 * `sessionStorage` (which dies with the tab), so closing the tab ends the
 * session. The choice itself lives in `sessionStorage`, so it is **per tab** and
 * never leaks to the next visitor on a shared machine.
 */
import { defaultStorage, sessionStorage } from '@aws-amplify/core';
import { cognitoUserPoolsTokenProvider } from 'aws-amplify/auth/cognito';

export const SHARED_DEVICE_KEY = 'myadmin.sharedDevice.v1';

function sessionStore(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

/** True when this tab has opted into shared-device mode. */
export function isSharedDevice(): boolean {
  try {
    return sessionStore()?.getItem(SHARED_DEVICE_KEY) === '1';
  } catch {
    return false;
  }
}

/** Set the shared-device flag for this tab and apply the matching token storage. */
export function setSharedDevice(enabled: boolean): void {
  try {
    const s = sessionStore();
    if (enabled) s?.setItem(SHARED_DEVICE_KEY, '1');
    else s?.removeItem(SHARED_DEVICE_KEY);
  } catch {
    /* sessionStorage unavailable — the flag is best-effort */
  }
  applySharedDeviceStorage();
}

/**
 * Point Amplify's Cognito token store at `sessionStorage` when this tab is in
 * shared-device mode, or back at the default (`localStorage`) otherwise. Call at
 * app bootstrap (before auth rehydrates) and whenever the user toggles the mode.
 */
export function applySharedDeviceStorage(): void {
  cognitoUserPoolsTokenProvider.setKeyValueStorage(
    isSharedDevice() ? sessionStorage : defaultStorage,
  );
}
