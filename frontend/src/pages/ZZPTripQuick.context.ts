/**
 * Parity helpers for the Quick Trip page (B4b).
 *
 * The paired phone renders the app's own screen, so the edge's `DeviceContext` has to be mapped onto
 * the shapes that screen already uses (`Vehicle`) — and the effects that consume them must stay
 * idempotent (fresh array identities in an effect are how the device page once looped). Split out of
 * `ZZPTripQuick.tsx` to keep the page under the file-size ceiling; the page re-imports these.
 *
 * Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/design.md §4
 */

import type { RoutePreset, Vehicle } from '../types/zzpTrips';
import type { DeviceContext } from '../services/deviceTripService';

/** The context's vehicle → the app's `Vehicle` shape (the selector and the form expect it). */
export const toVehicle = (v: DeviceContext['vehicle']): Vehicle => ({
  id: v.id,
  license_plate: v.license_plate,
  make: null,
  model: null,
  year_built: null,
  vin: null,
  vehicle_type: 'business',
  odometer_unit: 'km',
  owner_lease_company: null,
  start_odometer: v.start_odometer,
  start_date: '',
  is_active: true,
});

/** Same vehicles? (Identical values must not re-render — a fresh identity in an effect would loop.) */
export const sameVehicles = (a: Vehicle[], b: Vehicle[]): boolean =>
  a.length === b.length &&
  a.every(
    (v, i) =>
      v.id === b[i].id &&
      v.license_plate === b[i].license_plate &&
      v.start_odometer === b[i].start_odometer,
  );

/** Same presets (by id)? — the cards need identity only, not deep equality. */
export const samePresetIds = (a: RoutePreset[], b: RoutePreset[]): boolean =>
  a.length === b.length && a.every((p, i) => p.id === b[i].id);
