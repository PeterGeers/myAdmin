/**
 * Device trip service (B4b — the paired-device edge).
 *
 * Talks to the public `/api/public/zzp/*` routes with the `X-Device-Token` header and **no
 * session**: the credential B2 stored on this phone is the whole identity. A `401` means the
 * device is no longer paired (revoked or expired), which callers turn into "re-pair in the app";
 * a network failure is what the offline queue is for.
 *
 * Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/design.md §3, §4
 */

import type { RoutePreset } from '../types/zzpTrips';
import { authenticatedRequest } from './apiService';

const BASE = '/api/public/zzp';

/** What the phone needs to fill the form — the same data the app's screen renders, no ledger read. */
export interface DeviceContext {
  /** The token's own vehicle: the default selection in the form. */
  vehicle: { id: number; license_plate: string; start_odometer: number };
  /** Every active vehicle of the token's administration — the form's selector options. */
  vehicles: { id: number; license_plate: string; start_odometer: number }[];
  /** The tenant's route presets — the form's one-tap cards (parity with the app, approved 2026-12-11). */
  route_presets: RoutePreset[];
  last_end_odometer: number | null;
  last_end_address: string | null;
  tenant_name: string;
  trip_categories: string[];
  trip_purposes: string[];
}

/** The create payload — the app's own body, plus `client_uuid` (the idempotency key, stable across
 * retries). `client_name` (Klant) and `vehicle_id` (the selector) are validated server-side against
 * the token's administration; `administration`/`created_by` can never be sent. */
export interface DeviceTripInput {
  client_uuid: string;
  trip_date: string;
  start_time?: string | null;
  end_time?: string | null;
  start_address: string;
  start_odometer: number;
  end_address: string;
  end_odometer: number;
  trip_category: string;
  trip_purpose: string;
  client_name?: string | null;
  vehicle_id?: number;
  notes?: string | null;
}

export interface DeviceTripWarning {
  type: string;
  message: string;
  gap_km?: number;
  previous_end_odometer?: number;
  current_start_odometer?: number;
}

export interface DeviceTripResult {
  trip_id: number;
  distance_km: number | null;
  duplicate: boolean;
  next_start_km: number | null;
  warnings: DeviceTripWarning[];
}

/**
 * The device credential is gone (revoked/expired/unknown). The page must drop the stored token and
 * send the driver back to the app to pair again — never silently retry (R5.7).
 */
export class DeviceUnpairedError extends Error {
  constructor(message = 'This device is no longer paired') {
    super(message);
    this.name = 'DeviceUnpairedError';
  }
}

/** The edge refused the payload (validation, size, uuid, module) — retrying the same body is pointless. */
export class DeviceRequestError extends Error {
  readonly code: string;

  constructor(message: string, code: string) {
    super(message);
    this.name = 'DeviceRequestError';
    this.code = code;
  }
}

interface EdgeEnvelope<T> {
  success: boolean;
  data?: T;
  error?: string;
  code?: string;
  duplicate?: boolean;
  next_start_km?: number | null;
  warnings?: DeviceTripWarning[];
}

async function readEnvelope<T>(response: Response): Promise<EdgeEnvelope<T>> {
  let body: EdgeEnvelope<T> = { success: false };
  try {
    body = (await response.json()) as EdgeEnvelope<T>;
  } catch {
    // A proxy/HTML error page: fall through to the status-based error below.
  }

  if (response.status === 401) {
    throw new DeviceUnpairedError(body.error || undefined);
  }
  if (!response.ok || body.success === false) {
    throw new DeviceRequestError(
      body.error || `Request failed (${response.status})`,
      body.code || 'REQUEST_FAILED',
    );
  }
  return body;
}

/** RFC 4122 v4, preferring the platform generator and falling back to `getRandomValues`. */
export function newClientUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** Prefill data for the paired phone (vehicle, last reading/address, tenant lists). */
export async function getDeviceContext(token: string): Promise<DeviceContext> {
  const response = await authenticatedRequest(`${BASE}/trips/context`, {
    method: 'GET',
    skipAuth: true,
    headers: { 'X-Device-Token': token },
  });
  const body = await readEnvelope<DeviceContext>(response);
  return body.data as DeviceContext;
}

/**
 * Create a trip from the paired phone. Idempotent by `client_uuid`: a replay answers 200 with
 * `duplicate: true` and the same `trip_id`, so a retry never double-books kilometres.
 */
export async function createDeviceTrip(
  token: string,
  input: DeviceTripInput,
): Promise<DeviceTripResult> {
  const response = await authenticatedRequest(`${BASE}/trips`, {
    method: 'POST',
    skipAuth: true,
    headers: { 'X-Device-Token': token },
    body: JSON.stringify(input),
  });
  const body = await readEnvelope<{ trip_id: number; distance_km: number | null }>(response);
  return {
    trip_id: Number(body.data?.trip_id),
    distance_km: body.data?.distance_km ?? null,
    duplicate: Boolean(body.duplicate),
    next_start_km: body.next_start_km ?? null,
    warnings: body.warnings ?? [],
  };
}
