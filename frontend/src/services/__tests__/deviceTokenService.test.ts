/**
 * Tests for the B2 device-token frontend service.
 *
 * The API layer is mocked at the `apiService` boundary (steering `33`: no network in
 * unit tests). Covers: mint stores the credential, list/revoke envelopes, the storage
 * helpers' tolerance of junk, and that re-pairing revokes the previous device first.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('../apiService', () => ({
  authenticatedGet: vi.fn(),
  authenticatedPost: vi.fn(),
  authenticatedDelete: vi.fn(),
}));
import { authenticatedDelete, authenticatedGet, authenticatedPost } from '../apiService';
import {
  DEVICE_TOKEN_KEY,
  clearStoredToken,
  getStoredToken,
  listDevices,
  pairOrReplaceDevice,
  pairDevice,
  revokeDevice,
} from '../deviceTokenService';

// Fixture credentials — assembled from short parts so no literal in this file reads as a
// minted device token to a secret scanner (GitGuardian false positive on the `zzpd_v1_…`
// shape). The values are inert; the tests assert on identity, never on the string itself.
const FIXTURE_TOKEN = ['zzpd', 'v1', 'fixture'].join('_');
const FIXTURE_PREVIOUS_TOKEN = ['zzpd', 'v1', 'previous'].join('_');

const jsonResponse = (body: unknown, ok = true, status = 200) =>
  ({ ok, status, json: async () => body }) as unknown as Response;

const MINTED = {
  device_token_id: 12,
  token: FIXTURE_TOKEN,
  label: 'Mijn telefoon',
  vehicle_id: 3,
  token_prefix: FIXTURE_TOKEN,
  expires_at: '2027-06-08T00:00:00Z',
};

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
});

describe('pairDevice', () => {
  it('posts label + vehicle and stores the credential locally', async () => {
    vi.mocked(authenticatedPost).mockResolvedValue(
      jsonResponse({ success: true, data: MINTED }, true, 201),
    );

    const stored = await pairDevice('Mijn telefoon', 3);

    expect(authenticatedPost).toHaveBeenCalledWith('/api/zzp/device-tokens', {
      label: 'Mijn telefoon',
      vehicle_id: 3,
    });
    expect(stored.token).toBe(FIXTURE_TOKEN);
    expect(getStoredToken()).toEqual({
      token: FIXTURE_TOKEN,
      device_token_id: 12,
      label: 'Mijn telefoon',
      vehicle_id: 3,
      expires_at: '2027-06-08T00:00:00Z',
    });
    expect(localStorage.getItem(DEVICE_TOKEN_KEY)).toContain(FIXTURE_TOKEN);
  });

  it('surfaces the server error message and stores nothing', async () => {
    vi.mocked(authenticatedPost).mockResolvedValue(
      jsonResponse({ success: false, error: 'Device limit reached (5 active devices)' }, false, 400),
    );

    await expect(pairDevice('x', 3)).rejects.toThrow(/Device limit reached/);
    expect(getStoredToken()).toBeNull();
  });
});

describe('listDevices / revokeDevice', () => {
  it('returns the device list from the envelope', async () => {
    vi.mocked(authenticatedGet).mockResolvedValue(
      jsonResponse({
        success: true,
        data: [
          {
            id: 12,
            vehicle_id: 3,
            label: 'Mijn telefoon',
            token_prefix: FIXTURE_TOKEN,
            created_at: '2026-12-10T20:00:00Z',
            expires_at: '2027-06-08T00:00:00Z',
            state: 'active',
          },
        ],
      }),
    );

    const devices = await listDevices();
    expect(authenticatedGet).toHaveBeenCalledWith('/api/zzp/device-tokens');
    expect(devices[0].state).toBe('active');
  });

  it('deletes by id', async () => {
    vi.mocked(authenticatedDelete).mockResolvedValue(
      jsonResponse({ success: true, data: { id: 12 } }),
    );

    await revokeDevice(12);
    expect(authenticatedDelete).toHaveBeenCalledWith('/api/zzp/device-tokens/12');
  });
});

describe('storage helpers', () => {
  it('ignores junk in localStorage', () => {
    localStorage.setItem(DEVICE_TOKEN_KEY, 'not json');
    expect(getStoredToken()).toBeNull();

    localStorage.setItem(DEVICE_TOKEN_KEY, JSON.stringify({ token: 5 }));
    expect(getStoredToken()).toBeNull();
  });

  it('clears the key', () => {
    localStorage.setItem(DEVICE_TOKEN_KEY, JSON.stringify(MINTED));
    clearStoredToken();
    expect(localStorage.getItem(DEVICE_TOKEN_KEY)).toBeNull();
  });
});

describe('pairOrReplaceDevice', () => {
  it('revokes the previously stored device before minting a new one', async () => {
    localStorage.setItem(
      DEVICE_TOKEN_KEY,
      JSON.stringify({ ...MINTED, device_token_id: 99, token: FIXTURE_PREVIOUS_TOKEN }),
    );
    vi.mocked(authenticatedDelete).mockResolvedValue(
      jsonResponse({ success: true, data: { id: 99 } }),
    );
    vi.mocked(authenticatedPost).mockResolvedValue(
      jsonResponse({ success: true, data: { ...MINTED, device_token_id: 100 } }, true, 201),
    );

    const stored = await pairOrReplaceDevice('Nieuwe telefoon', 3);

    expect(authenticatedDelete).toHaveBeenCalledWith('/api/zzp/device-tokens/99');
    expect(stored.device_token_id).toBe(100);
    expect(getStoredToken()?.device_token_id).toBe(100);
  });

  it('still pairs when the old device was already revoked elsewhere', async () => {
    localStorage.setItem(
      DEVICE_TOKEN_KEY,
      JSON.stringify({ ...MINTED, device_token_id: 99, token: FIXTURE_PREVIOUS_TOKEN }),
    );
    vi.mocked(authenticatedDelete).mockRejectedValue(new Error('Device 99 not found'));
    vi.mocked(authenticatedPost).mockResolvedValue(
      jsonResponse({ success: true, data: MINTED }, true, 201),
    );

    const stored = await pairOrReplaceDevice('Mijn telefoon', 3);
    expect(stored.device_token_id).toBe(12);
  });
});