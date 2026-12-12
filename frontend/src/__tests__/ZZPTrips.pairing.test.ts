/**
 * B2 — the pairing entry point on the Rittenregistratie tab.
 *
 * RENDER-FREE BY DESIGN, matching its siblings `ZZPTrips.test.tsx` and
 * `ZZPTripsBillingAbsence.test.ts`: mounting this page in jsdom has driven the vitest
 * worker out of memory, so these assertions read the real source. They pin the three
 * facts this spec added — and the quick-entry properties B4b had to preserve while adding
 * device mode (the GPS handler now lives in `useQuickTripGeolocation`, split out of the page).
 */

import fs from 'fs';
import path from 'path';
import { describe, it, expect } from 'vitest';

const read = (rel: string): string => fs.readFileSync(path.resolve(__dirname, rel), 'utf-8');
const trips = read('../pages/ZZPTrips.tsx');
const quick = read('../pages/ZZPTripQuick.tsx');
const gps = read('../hooks/useQuickTripGeolocation.ts');
const panel = read('../components/zzp/DevicePairingPanel.tsx');

describe('B2 - pairing entry point on the Rittenregistratie tab', () => {
  it('renders one extra button that opens the pairing panel', () => {
    expect(trips).toContain('data-testid="device-pairing-open"');
    expect(trips).toContain('devicePairing.onOpen');
    expect(trips).toContain("t('devicePairing.pairButton')");
  });

  it('mounts the panel with the page vehicles and the selected vehicle', () => {
    expect(trips).toContain('<DevicePairingPanel');
    expect(trips).toMatch(/vehicles=\{vehicles\}/);
    expect(trips).toMatch(/defaultVehicleId=\{selectedVehicle\}/);
  });

  it('does not gate the button behind a feature flag (B2 ships with B4b)', () => {
    expect(trips).not.toContain('VITE_ZZP_DEVICE_PAIRING');
    expect(panel).not.toContain('VITE_ZZP_DEVICE_PAIRING');
  });
});

describe('B2 - the existing quick entry is untouched', () => {
  it('keeps the GPS button bound to the destination field only', () => {
    // The single GPS action fills the END address; there is no GPS handler for From.
    // B4b split the handler into `useQuickTripGeolocation` (the page was over the 800-line
    // ceiling), so the guarded property — exactly ONE GPS call, and it never fills From — is
    // asserted over page + hook together, against its new home rather than the old line.
    expect(quick).toContain("getLocation: 'GPS'");
    expect(quick).toContain('useQuickTripGeolocation');
    expect(`${quick}\n${gps}`.match(/getCurrentPosition/g) ?? []).toHaveLength(1);
    expect(gps).not.toMatch(/setStartAddress\([^)]*latitude/);
    expect(quick).not.toMatch(/setStartAddress\([^)]*latitude/);
  });

  it('keeps the from-previous-end prefill (address + odometer, vehicle fallback)', () => {
    expect(quick).toContain('setStartAddress(last.end_address)');
    expect(quick).toContain('setStartOdometer(String(last.end_odometer))');
    expect(quick).toContain('setStartOdometer(String(vehicle.start_odometer))');
  });

  it('keeps the route preset cards', () => {
    expect(quick).toContain('<RoutePresetCards');
    expect(quick).toContain('getRoutePresets');
  });
});