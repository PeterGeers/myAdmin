/**
 * Tests for the B4b offline queue.
 *
 * Covers R5.6 (queue on a network failure with the **same** `client_uuid`; survive a reload; show a
 * count; manual "send now") and R5.7 (`401` → stop and report "unpaired" so the page drops the token).
 * `deviceTripService` is mocked, so nothing here touches the network.
 */

import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('../../services/deviceTripService', async () => {
  const actual = await vi.importActual<typeof import('../../services/deviceTripService')>(
    '../../services/deviceTripService',
  );
  return { ...actual, createDeviceTrip: vi.fn() };
});
import { createDeviceTrip, DeviceUnpairedError, type DeviceTripInput } from '../../services/deviceTripService';
import {
  DEVICE_QUEUE_KEY,
  enqueue,
  flushQueue,
  readQueue,
  useDeviceTripQueue,
  writeQueue,
} from '../useDeviceTripQueue';

const TOKEN = ['zzpd', 'v1', 'fixture'].join('_');

const INPUT: DeviceTripInput = {
  client_uuid: '',
  trip_date: '2026-12-11',
  start_address: 'A',
  end_address: 'B',
  start_odometer: 128450,
  end_odometer: 128487,
  trip_category: 'Zakelijk',
  trip_purpose: 'Klantbezoek',
};

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
});

describe('enqueue', () => {
  it('assigns ONE uuid and uses it for both the entry and its payload', () => {
    const next = enqueue([], INPUT);
    expect(next).toHaveLength(1);
    expect(next[0].client_uuid).toMatch(/^[0-9a-f-]{36}$/i);
    // The idempotency key must be identical in both places, or a retry would double-book.
    expect(next[0].input.client_uuid).toEqual(next[0].client_uuid);
    expect(next[0].attempts).toBe(0);
  });

  it('keeps a caller-supplied uuid (a retry must reuse it)', () => {
    const uuid = '6f1c3a9e-6f5b-4a4f-9c2e-3d1b7a8e5f01';
    const next = enqueue([], { ...INPUT, client_uuid: uuid });
    expect(next[0].client_uuid).toEqual(uuid);
    expect(next[0].input.client_uuid).toEqual(uuid);
  });

  it('survives a reload — the queue lives in localStorage', () => {
    enqueue([], INPUT);
    expect(localStorage.getItem(DEVICE_QUEUE_KEY)).toBeTruthy();
    expect(readQueue()).toHaveLength(1);
  });

  it('ignores junk in storage instead of half-applying it', () => {
    localStorage.setItem(DEVICE_QUEUE_KEY, '{"not":"an array"}');
    expect(readQueue()).toEqual([]);
    localStorage.setItem(DEVICE_QUEUE_KEY, '[{"client_uuid":"x"}]');
    expect(readQueue()).toEqual([]);
  });
});

describe('flushQueue', () => {
  it('removes what was sent and reports the count', async () => {
    vi.mocked(createDeviceTrip).mockResolvedValue({
      trip_id: 1,
      distance_km: 37,
      duplicate: false,
      next_start_km: 128487,
      warnings: [],
    });
    const items = enqueue([], INPUT);

    const { remaining, outcome } = await flushQueue(items, TOKEN);

    expect(outcome).toEqual({ sent: 1, failed: 0, unpaired: false });
    expect(remaining).toEqual([]);
    expect(readQueue()).toEqual([]);
  });

  it('counts a replay as sent (the edge answers 200 duplicate)', async () => {
    vi.mocked(createDeviceTrip).mockResolvedValue({
      trip_id: 1,
      distance_km: 37,
      duplicate: true,
      next_start_km: null,
      warnings: [],
    });
    const { outcome } = await flushQueue(enqueue([], INPUT), TOKEN);
    expect(outcome.sent).toBe(1);
  });

  it('KEEPS a network failure with its attempts bumped and the same uuid', async () => {
    vi.mocked(createDeviceTrip).mockRejectedValue(new Error('NetworkError when attempting to fetch'));
    const items = enqueue([], INPUT);
    const uuid = items[0].client_uuid;

    const { remaining, outcome } = await flushQueue(items, TOKEN);

    expect(outcome).toEqual({ sent: 0, failed: 1, unpaired: false });
    expect(remaining).toHaveLength(1);
    expect(remaining[0].client_uuid).toEqual(uuid);
    expect(remaining[0].attempts).toBe(1);
    expect(remaining[0].last_error).toContain('NetworkError');
    expect(readQueue()[0].attempts).toBe(1);
  });

  it('STOPS on 401 and reports unpaired so the page can drop the token', async () => {
    vi.mocked(createDeviceTrip).mockRejectedValue(new DeviceUnpairedError());
    const items = [...enqueue([], INPUT), ...enqueue([], { ...INPUT, start_odometer: 128487 })];

    const { outcome } = await flushQueue(items, TOKEN);

    expect(outcome.unpaired).toBe(true);
    expect(createDeviceTrip).toHaveBeenCalledTimes(1); // it did not keep hammering the edge
  });
});

describe('useDeviceTripQueue', () => {
  it('shows the pending count, sends on demand, and calls back when unpaired', async () => {
    vi.mocked(createDeviceTrip).mockRejectedValue(new DeviceUnpairedError());
    const onUnpaired = vi.fn();

    const { result } = renderHook(() => useDeviceTripQueue(TOKEN, onUnpaired));
    expect(result.current.count).toBe(0);

    act(() => {
      result.current.add(INPUT);
    });
    expect(result.current.count).toBe(1);

    await act(async () => {
      await result.current.sendNow();
    });

    expect(onUnpaired).toHaveBeenCalledTimes(1);
  });

  it('treats a missing token as unpaired without calling the edge', async () => {
    const onUnpaired = vi.fn();
    const { result } = renderHook(() => useDeviceTripQueue(null, onUnpaired));

    await act(async () => {
      await result.current.sendNow();
    });

    expect(createDeviceTrip).not.toHaveBeenCalled();
    expect(onUnpaired).toHaveBeenCalled();
  });

  it('seeds itself from storage, so a reload keeps what is pending', () => {
    writeQueue(enqueue([], INPUT));
    const { result } = renderHook(() => useDeviceTripQueue(TOKEN));
    expect(result.current.count).toBe(1);
  });
});
