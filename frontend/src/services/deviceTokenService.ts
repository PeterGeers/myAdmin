/**
 * Device-token service (B2 — device pairing).
 *
 * The pairing credential is minted by the backend into THIS browser and kept in
 * `localStorage` under DEVICE_TOKEN_KEY, so a later device page (B4b) can use it without
 * a login. Nothing here is a session: the token is not sent to `/api/zzp/*`.
 *
 * Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-intake/design.md §3, §4
 */

import { authenticatedDelete, authenticatedGet, authenticatedPost } from './apiService';

const BASE = '/api/zzp/device-tokens';

/** Stable key; versioned so a shape change can never be read as the old one. */
export const DEVICE_TOKEN_KEY = 'myadmin.zzp.deviceToken.v1';

export type DeviceState = 'active' | 'revoked' | 'expired';

export interface StoredDeviceToken {
  token: string;
  device_token_id: number;
  label: string;
  vehicle_id: number;
  expires_at: string;
}

export interface DeviceTokenListItem {
  id: number;
  vehicle_id: number;
  vehicle_label?: string | null;
  label: string;
  token_prefix: string;
  created_at: string;
  expires_at: string;
  last_used_at?: string | null;
  revoked_at?: string | null;
  revoked_by?: string | null;
  state: DeviceState;
}

export interface MintResult {
  device_token_id: number;
  token: string;
  label: string;
  vehicle_id: number;
  token_prefix: string;
  expires_at: string;
}

interface ApiEnvelope<T> {
  success: boolean;
  data: T;
  error?: string;
}

async function readEnvelope<T>(response: Response): Promise<T> {
  const body = (await response.json()) as ApiEnvelope<T>;
  if (!response.ok || body.success === false) {
    throw new Error(body.error || `Request failed (${response.status})`);
  }
  return body.data;
}

/** Mint a device token for a vehicle and store it on this device (plaintext arrives once). */
export async function pairDevice(label: string, vehicleId: number): Promise<StoredDeviceToken> {
  const response = await authenticatedPost(BASE, { label, vehicle_id: vehicleId });
  const data = await readEnvelope<MintResult>(response);

  const stored: StoredDeviceToken = {
    token: data.token,
    device_token_id: data.device_token_id,
    label: data.label,
    vehicle_id: data.vehicle_id,
    expires_at: data.expires_at,
  };
  saveStoredToken(stored);
  return stored;
}

export async function listDevices(): Promise<DeviceTokenListItem[]> {
  const response = await authenticatedGet(BASE);
  return readEnvelope<DeviceTokenListItem[]>(response);
}

export async function revokeDevice(deviceId: number): Promise<void> {
  const response = await authenticatedDelete(`${BASE}/${deviceId}`);
  await readEnvelope<{ id: number }>(response);
}

/** The token currently held by this browser, or null. */
export function getStoredToken(): StoredDeviceToken | null {
  try {
    const raw = localStorage.getItem(DEVICE_TOKEN_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredDeviceToken;
    if (!parsed || typeof parsed.token !== 'string' || typeof parsed.device_token_id !== 'number') {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function saveStoredToken(value: StoredDeviceToken): void {
  try {
    localStorage.setItem(DEVICE_TOKEN_KEY, JSON.stringify(value));
  } catch {
    // Private mode / quota: pairing still worked server-side; the caller shows the warning.
  }
}

export function clearStoredToken(): void {
  try {
    localStorage.removeItem(DEVICE_TOKEN_KEY);
  } catch {
    // nothing to do — the key is already unreachable
  }
}

/**
 * Pair this device, replacing any credential it already holds.
 *
 * The previous row is revoked first (server-side, R2.5/R2.6) and the local key is
 * overwritten, so a browser never keeps a stale token.
 */
export async function pairOrReplaceDevice(
  label: string,
  vehicleId: number,
): Promise<StoredDeviceToken> {
  const existing = getStoredToken();
  if (existing && existing.device_token_id) {
    try {
      await revokeDevice(existing.device_token_id);
    } catch {
      // Already gone server-side (replaced from another device) — proceed.
    }
    clearStoredToken();
  }
  return pairDevice(label, vehicleId);
}