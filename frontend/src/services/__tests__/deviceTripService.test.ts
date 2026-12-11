/**
 * Tests for the B4b device-trip service.
 *
 * The API layer is mocked at the `apiService` boundary (steering `33`: no network in unit tests).
 * Covers: the token header and `skipAuth`, the context/create payloads, `401` → DeviceUnpairedError,
 * an edge validation error → DeviceRequestError, warnings passthrough, and `newClientUuid`.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('../apiService', () => ({
  authenticatedRequest: vi.fn(),
}));
import { authenticatedRequest } from '../apiService';
import {
  DeviceRequestError,
  DeviceUnpairedError,
  createDeviceTrip,
  getDeviceContext,
  newClientUuid,
  type DeviceTripInput,
} from '../deviceTripService';

// Assembled from parts so no literal here reads as a minted credential to a secret scanner.
const TOKEN = ['zzpd', 'v1', 'fixture'].join('_');

const jsonResponse = (body: unknown, ok = true, status = 200) =>
  ({ ok, status, json: async () => body }) as unknown as Response;

const CONTEXT = {
  vehicle: { id: 3, license_plate: 'BUS-01', start_odometer: 128000 },
  last_end_odometer: 128450,
  last_end_address: 'Hoofdstraat 1, Utrecht',
  tenant_name: 'Testbedrijf BV',
  trip_categories: ['Zakelijk', 'Privé'],
  trip_purposes: ['Klantbezoek'],
};

const INPUT: DeviceTripInput = {
  client_uuid: '6f1c3a9e-6f5b-4a4f-9c2e-3d1b7a8e5f01',
  trip_date: '2026-12-11',
  start_address: 'A',
  end_address: 'B',
  start_odometer: 128450,
  end_odometer: 128487,
  trip_category: 'Zakelijk',
  trip_purpose: 'Klantbezoek',
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe('getDeviceContext', () => {
  it('sends the token header, no session, and returns the prefill data', async () => {
    vi.mocked(authenticatedRequest).mockResolvedValue(
      jsonResponse({ success: true, data: CONTEXT }),
    );

    await expect(getDeviceContext(TOKEN)).resolves.toEqual(CONTEXT);

    expect(authenticatedRequest).toHaveBeenCalledWith('/api/public/zzp/trips/context', {
      method: 'GET',
      skipAuth: true,
      headers: { 'X-Device-Token': TOKEN },
    });
  });
});

describe('createDeviceTrip', () => {
  it('posts the payload and reports the created trip', async () => {
    vi.mocked(authenticatedRequest).mockResolvedValue(
      jsonResponse(
        {
          success: true,
          data: { trip_id: 4711, distance_km: 37 },
          next_start_km: 128487,
          warnings: [],
        },
        true,
        201,
      ),
    );

    const result = await createDeviceTrip(TOKEN, INPUT);

    expect(result).toEqual({
      trip_id: 4711,
      distance_km: 37,
      duplicate: false,
      next_start_km: 128487,
      warnings: [],
    });
    expect(authenticatedRequest).toHaveBeenCalledWith('/api/public/zzp/trips', {
      method: 'POST',
      skipAuth: true,
      headers: { 'X-Device-Token': TOKEN },
      body: JSON.stringify(INPUT),
    });
  });

  it('passes gap warnings through and never blocks on them', async () => {
    vi.mocked(authenticatedRequest).mockResolvedValue(
      jsonResponse(
        {
          success: true,
          data: { trip_id: 4712, distance_km: 12 },
          next_start_km: 128487,
          warnings: [{ type: 'odometer_gap', message: 'Gap of 12 km detected', gap_km: 12 }],
        },
        true,
        201,
      ),
    );

    const result = await createDeviceTrip(TOKEN, INPUT);
    expect(result.warnings).toEqual([
      { type: 'odometer_gap', message: 'Gap of 12 km detected', gap_km: 12 },
    ]);
  });

  it('reads a replay as a duplicate with the same trip', async () => {
    vi.mocked(authenticatedRequest).mockResolvedValue(
      jsonResponse(
        { success: true, duplicate: true, data: { trip_id: 4711, distance_km: 37 } },
        true,
        200,
      ),
    );

    const result = await createDeviceTrip(TOKEN, INPUT);
    expect(result.duplicate).toBe(true);
    expect(result.trip_id).toBe(4711);
  });

  it('turns 401 into DeviceUnpairedError so the page can drop the token', async () => {
    vi.mocked(authenticatedRequest).mockResolvedValue(
      jsonResponse({ success: false, code: 'DEVICE_TOKEN_INVALID', error: 'Device token is invalid' }, false, 401),
    );

    await expect(createDeviceTrip(TOKEN, INPUT)).rejects.toBeInstanceOf(DeviceUnpairedError);
  });

  it('turns a refused payload into DeviceRequestError carrying the edge code', async () => {
    vi.mocked(authenticatedRequest).mockResolvedValue(
      jsonResponse(
        {
          success: false,
          code: 'VALIDATION_FAILED',
          error: 'Unsupported field(s) for a device create',
          errors: ['client_name'],
        },
        false,
        400,
      ),
    );

    await expect(createDeviceTrip(TOKEN, INPUT)).rejects.toMatchObject({
      name: 'DeviceRequestError',
      code: 'VALIDATION_FAILED',
    });
    await expect(createDeviceTrip(TOKEN, INPUT)).rejects.toBeInstanceOf(DeviceRequestError);
  });

  it('survives a non-JSON error body (a proxy page) with a status-based error', async () => {
    vi.mocked(authenticatedRequest).mockResolvedValue({
      ok: false,
      status: 502,
      json: async () => {
        throw new Error('not json');
      },
    } as unknown as Response);

    await expect(createDeviceTrip(TOKEN, INPUT)).rejects.toMatchObject({ code: 'REQUEST_FAILED' });
  });
});

describe('newClientUuid', () => {
  it('is a v4 UUID and differs every call (the idempotency key must be unique)', () => {
    const first = newClientUuid();
    const second = newClientUuid();
    expect(first).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
    );
    expect(first).not.toEqual(second);
  });
});
