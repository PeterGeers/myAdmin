/**
 * Offline queue for device trips (B4b — the paired-device edge).
 *
 * A driver in a tunnel must not lose an entry: a failed send is kept in `localStorage` **with the
 * same `client_uuid`**, and the edge's idempotency turns a later retry into a `200 duplicate` rather
 * than a second row (R5.6). The queue survives a reload and exposes its count plus a manual
 * "send now"; a `401` stops the flush and drops the credential (R5.7).
 *
 * Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/design.md §4, requirements R5
 */

import { useCallback, useMemo, useState } from 'react';
import {
  DeviceUnpairedError,
  createDeviceTrip,
  newClientUuid,
  type DeviceTripInput,
} from '../services/deviceTripService';

/** Versioned so a shape change can never be read as the old one. */
export const DEVICE_QUEUE_KEY = 'myadmin.zzp.deviceQueue.v1';

export interface QueuedDeviceTrip {
  client_uuid: string;
  input: DeviceTripInput;
  queued_at: string;
  attempts: number;
  last_error?: string;
}

/** Shape guard: an unknown/older queue is discarded instead of half-applied. */
export function isQueuedDeviceTrip(value: unknown): value is QueuedDeviceTrip {
  if (typeof value !== 'object' || value === null) return false;
  const item = value as Record<string, unknown>;
  const input = item.input as Record<string, unknown> | undefined;
  return (
    typeof item.client_uuid === 'string' &&
    typeof item.attempts === 'number' &&
    typeof input === 'object' &&
    input !== null &&
    typeof input.client_uuid === 'string'
  );
}

export function readQueue(): QueuedDeviceTrip[] {
  try {
    const raw = localStorage.getItem(DEVICE_QUEUE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? parsed.filter(isQueuedDeviceTrip) : [];
  } catch {
    return [];
  }
}

export function writeQueue(items: QueuedDeviceTrip[]): void {
  try {
    if (items.length === 0) {
      localStorage.removeItem(DEVICE_QUEUE_KEY);
      return;
    }
    localStorage.setItem(DEVICE_QUEUE_KEY, JSON.stringify(items));
  } catch {
    // Private mode / quota: the entry is lost locally, but nothing else breaks.
  }
}

/** Add an entry, assigning the idempotency key once when the caller does not have one yet. */
export function enqueue(
  items: QueuedDeviceTrip[],
  input: DeviceTripInput,
): QueuedDeviceTrip[] {
  const clientUuid = input.client_uuid || newClientUuid();
  const entry: QueuedDeviceTrip = {
    client_uuid: clientUuid,
    input: { ...input, client_uuid: clientUuid },
    queued_at: new Date().toISOString(),
    attempts: 0,
  };
  const next = [...items, entry];
  writeQueue(next);
  return next;
}

export interface FlushOutcome {
  sent: number;
  failed: number;
  /** True when the flush stopped because the credential is gone — the caller drops the token. */
  unpaired: boolean;
}

/**
 * Send everything queued, oldest first.
 *
 * A success (including a `200 duplicate`) removes the entry; a validation error removes it too,
 * because retrying an invalid body can never succeed — the driver must fix it; a network error
 * leaves it in place with an incremented attempt count.
 */
export async function flushQueue(
  items: QueuedDeviceTrip[],
  token: string,
): Promise<{ remaining: QueuedDeviceTrip[]; outcome: FlushOutcome }> {
  let remaining = [...items];
  const outcome: FlushOutcome = { sent: 0, failed: 0, unpaired: false };

  for (const entry of items) {
    try {
      await createDeviceTrip(token, entry.input);
      remaining = remaining.filter((item) => item.client_uuid !== entry.client_uuid);
      outcome.sent += 1;
    } catch (error) {
      if (error instanceof DeviceUnpairedError) {
        outcome.unpaired = true;
        writeQueue(remaining);
        return { remaining, outcome };
      }
      remaining = remaining.map((item) =>
        item.client_uuid === entry.client_uuid
          ? {
              ...item,
              attempts: item.attempts + 1,
              last_error: error instanceof Error ? error.message : 'send failed',
            }
          : item,
      );
      outcome.failed += 1;
    }
  }

  writeQueue(remaining);
  return { remaining, outcome };
}

export interface UseDeviceTripQueue {
  pending: QueuedDeviceTrip[];
  count: number;
  add: (input: DeviceTripInput) => void;
  sendNow: () => Promise<FlushOutcome>;
}

/**
 * The queue as React state, seeded from `localStorage` so a reload keeps what is pending.
 *
 * `onUnpaired` is the caller's "drop the token" reaction (R5.7) — the hook itself never touches
 * the credential.
 */
export function useDeviceTripQueue(
  token: string | null,
  onUnpaired?: () => void,
): UseDeviceTripQueue {
  const [pending, setPending] = useState<QueuedDeviceTrip[]>(() => readQueue());

  const add = useCallback((input: DeviceTripInput) => {
    setPending((current) => enqueue(current, input));
  }, []);

  const sendNow = useCallback(async (): Promise<FlushOutcome> => {
    if (!token) {
      // No credential at all is the same state as a rejected one: react once, don't call the edge.
      onUnpaired?.();
      return { sent: 0, failed: 0, unpaired: true };
    }
    const { remaining, outcome } = await flushQueue(readQueue(), token);
    setPending(remaining);
    if (outcome.unpaired) onUnpaired?.();
    return outcome;
  }, [token, onUnpaired]);

  return useMemo(
    () => ({ pending, count: pending.length, add, sendNow }),
    [pending, add, sendNow],
  );
}
