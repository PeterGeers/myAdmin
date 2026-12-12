/**
 * Device-mode + parity tests (B4b — the paired-device edge).
 *
 * The point of this suite: the paired phone renders the **same page** as the app (the same component
 * at the app's own URL), so the tests drive the real page through the real provider and assert that
 * **the same fields and controls appear in both modes** — presets, Klant, the vehicle selector, the
 * same inputs — with only the credential differing. A field hidden behind a mode flag fails here.
 *
 * Also covered: the three handshake states (unpaired / ready / unpaired-after-401), the prefill from
 * the scoped context, the offline queue with a manual "send now" and a stable `client_uuid`.
 *
 * Assertions use test ids and the page's hardcoded labels, so the suite does not depend on which
 * language the i18n detector picks in jsdom.
 */

import { vi, describe, it, expect, beforeEach } from 'vitest';

vi.mock('../services/deviceTokenService', () => ({
  getStoredToken: vi.fn(),
  clearStoredToken: vi.fn(),
}));
vi.mock('../services/deviceTripService', async () => {
  const actual = await vi.importActual<typeof import('../services/deviceTripService')>(
    '../services/deviceTripService',
  );
  return { ...actual, getDeviceContext: vi.fn(), createDeviceTrip: vi.fn() };
});
vi.mock('../services/geocodingService', () => ({
  reverseGeocode: vi.fn(),
  formatAddressLine: vi.fn((address: { street?: string }) => address?.street ?? 'GEOCODED'),
}));
vi.mock('../services/tripService', () => ({ createTrip: vi.fn(), getTrips: vi.fn() }));
vi.mock('../services/vehicleService', () => ({ getVehicles: vi.fn() }));
vi.mock('../services/routePresetService', () => ({ getRoutePresets: vi.fn() }));

import React from 'react';
import '../i18n'; // real resources for the page's copy (nl/en) — assertions still use test ids
import DeviceModeProvider from '../components/zzp/DeviceModeProvider';
import ZZPTripQuick from '../pages/ZZPTripQuick';
import { clearStoredToken, getStoredToken } from '../services/deviceTokenService';
import {
  DeviceUnpairedError,
  createDeviceTrip,
  getDeviceContext,
  type DeviceContext,
} from '../services/deviceTripService';
import { getVehicles } from '../services/vehicleService';
import { getRoutePresets } from '../services/routePresetService';
import { reverseGeocode } from '../services/geocodingService';
import { DEVICE_QUEUE_KEY } from '../hooks/useDeviceTripQueue';
import { render, screen, fireEvent, waitFor, within } from '@/test-utils';

const TOKEN = ['zzpd', 'v1', 'fixture'].join('_');

const PRESETS = [
  {
    id: 7,
    from_address: 'Hoofdstraat 1, Utrecht',
    to_address: 'Klantlaan 2, Utrecht',
    default_category: 'Zakelijk',
    default_purpose: 'Klantbezoek',
    typical_distance_km: 37,
    use_count: 9,
    is_manual: true,
  },
];

const CONTEXT: DeviceContext = {
  vehicle: { id: 3, license_plate: 'BUS-01', start_odometer: 128000 },
  vehicles: [
    { id: 3, license_plate: 'BUS-01', start_odometer: 128000 },
    { id: 4, license_plate: 'BUS-02', start_odometer: 90000 },
  ],
  route_presets: PRESETS,
  last_end_odometer: 128450,
  last_end_address: 'Hoofdstraat 1, Utrecht',
  tenant_name: 'Testbedrijf BV',
  trip_categories: ['Zakelijk', 'Privé'],
  trip_purposes: ['Klantbezoek'],
};

const storedToken = { token: TOKEN, device_token_id: 11, label: 'Van 1', vehicle_id: 3, expires_at: '' };

/** The paired phone: the provider plus the app's own page — exactly what App.tsx renders. */
const renderDevice = () =>
  render(
    <DeviceModeProvider>
      <ZZPTripQuick />
    </DeviceModeProvider>,
  );

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
});

describe('the paired phone states', () => {
  it('with no token: points at pairing in the app and renders no form', async () => {
    vi.mocked(getStoredToken).mockReturnValue(null);
    renderDevice();

    expect(await screen.findByTestId('device-unpaired')).toBeInTheDocument();
    expect(screen.queryByText('REGISTREER RIT')).toBeNull();
    expect(getDeviceContext).not.toHaveBeenCalled();
  });

  it('when the credential is rejected: forgets it and says the device is not paired', async () => {
    vi.mocked(getStoredToken).mockReturnValue(storedToken);
    vi.mocked(getDeviceContext).mockRejectedValue(new DeviceUnpairedError());
    renderDevice();

    expect(await screen.findByTestId('device-unpaired')).toBeInTheDocument();
    expect(clearStoredToken).toHaveBeenCalled();
  });

  it('when the network is down: offers a retry instead of a broken form', async () => {
    vi.mocked(getStoredToken).mockReturnValue(storedToken);
    vi.mocked(getDeviceContext).mockRejectedValue(new Error('NetworkError'));
    renderDevice();

    expect(await screen.findByTestId('device-error')).toBeInTheDocument();
  });
});

/** The paired phone with a valid credential and the same data the app's screen renders. */
const renderDeviceReady = async () => {
  vi.mocked(getStoredToken).mockReturnValue(storedToken);
  vi.mocked(getDeviceContext).mockResolvedValue(CONTEXT);
  renderDevice();
  // The form is on screen once the handshake is ready.
  await screen.findByText('REGISTREER RIT');
};

describe('parity: the same screen as the app (approved 2026-12-11)', () => {
  it('renders the same controls as the logged-in page — presets, Klant, the vehicle selector', async () => {
    await renderDeviceReady();

    // Route presets, the one-tap cards, are here (they come from the context on a paired phone).
    expect(screen.getByText('Snelkeuze route')).toBeInTheDocument();
    expect(
      await screen.findByRole('button', {
        name: /Hoofdstraat 1, Utrecht naar Klantlaan 2, Utrecht/,
      }),
    ).toBeInTheDocument();

    // The Klant field is here, and it is a real input (not a dead control).
    const klant = screen.getByLabelText('Klant');
    expect(klant).toBeInTheDocument();
    fireEvent.change(klant, { target: { value: 'Acme BV' } });
    expect((klant as HTMLInputElement).value).toBe('Acme BV');

    // The vehicle selector is here, with every active vehicle of this administration.
    const select = screen.getByLabelText('Selecteer voertuig') as HTMLSelectElement;
    expect(select).toBeInTheDocument();
    expect([...select.options].map((o) => o.value)).toEqual(['3', '4']);
    expect([...select.options].map((o) => o.textContent?.trim().split(' ')[0])).toEqual([
      'BUS-01',
      'BUS-02',
    ]);

    // The same form fields as the app: From/To, both odometers, category and purpose.
    expect(screen.getByPlaceholderText('Van')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('Naar')).toBeInTheDocument();
    expect(screen.getByLabelText('Start km-stand')).toBeInTheDocument();
    expect(screen.getByLabelText('Eind km-stand')).toBeInTheDocument();

    // The edge is the only data source in device mode — the authenticated services are never called.
    expect(getVehicles).not.toHaveBeenCalled();
    expect(getRoutePresets).not.toHaveBeenCalled();
  });

  it('prefills From from the context on open — never from GPS', async () => {
    await renderDeviceReady();

    await waitFor(() => expect(screen.getByLabelText('Start km-stand')).toHaveValue('128450'));
    expect((screen.getByPlaceholderText('Van') as HTMLInputElement).value).toBe(
      'Hoofdstraat 1, Utrecht',
    );
    // The GPS control is present (same page) but nothing GPS-derived runs on open.
    expect(screen.getByLabelText('GPS-locatie ophalen voor bestemming')).toBeInTheDocument();
    expect(reverseGeocode).not.toHaveBeenCalled();
  });

  it('saves the same body as the app — with Klant and the selected vehicle', async () => {
    await renderDeviceReady();
    vi.mocked(createDeviceTrip).mockResolvedValue({
      trip_id: 4711,
      distance_km: 37,
      duplicate: false,
      next_start_km: 128487,
      warnings: [],
    });

    fireEvent.change(screen.getByLabelText('Klant'), { target: { value: 'Acme BV' } });
    fireEvent.change(screen.getByPlaceholderText('Naar'), { target: { value: 'Klantlaan 2' } });
    fireEvent.change(screen.getByLabelText('Eind km-stand'), { target: { value: '128487' } });
    // Comboboxes in order: vehicle, category, purpose.
    const combos = screen.getAllByRole('combobox');
    fireEvent.change(combos[2], { target: { value: 'Klantbezoek' } });
    fireEvent.click(screen.getByText('REGISTREER RIT'));

    await waitFor(() => expect(createDeviceTrip).toHaveBeenCalled());
    const [token, payload] = vi.mocked(createDeviceTrip).mock.calls[0];
    expect(token).toBe(TOKEN);
    expect(payload).toMatchObject({
      start_address: 'Hoofdstraat 1, Utrecht',
      end_address: 'Klantlaan 2',
      start_odometer: 128450,
      end_odometer: 128487,
      trip_category: 'Zakelijk',
      trip_purpose: 'Klantbezoek',
      // Parity: the Klant note and the selector's vehicle travel in the body, like in the app.
      client_name: 'Acme BV',
      vehicle_id: 3,
    });
    expect(payload.client_uuid).toMatch(/^[0-9a-f-]{36}$/i);
    // Identity keys are never part of the body.
    expect(payload).not.toHaveProperty('administration');
    expect(payload).not.toHaveProperty('created_by');
    // The next entry starts where this one ended.
    await waitFor(() => expect(screen.getByLabelText('Start km-stand')).toHaveValue('128487'));
  });
});

describe('the offline queue (R5.6)', () => {
  const fillAndSubmit = async () => {
    fireEvent.change(screen.getByPlaceholderText('Naar'), { target: { value: 'Klantlaan 2' } });
    fireEvent.change(screen.getByLabelText('Eind km-stand'), { target: { value: '128487' } });
    const combos = screen.getAllByRole('combobox');
    fireEvent.change(combos[2], { target: { value: 'Klantbezoek' } });
    fireEvent.click(screen.getByText('REGISTREER RIT'));
  };

  it('queues the entry on a network failure and shows the count plus "send now"', async () => {
    await renderDeviceReady();
    vi.mocked(createDeviceTrip).mockRejectedValue(new Error('NetworkError'));

    await fillAndSubmit();

    expect(await screen.findByTestId('device-queue-chip')).toBeInTheDocument();
    const queued = JSON.parse(localStorage.getItem(DEVICE_QUEUE_KEY) as string);
    expect(queued).toHaveLength(1);
    // One uuid, used both as the queue key and inside the payload — a retry cannot double-book.
    expect(queued[0].client_uuid).toEqual(queued[0].input.client_uuid);
  });

  it('retries a queued entry with the SAME client_uuid when "send now" is pressed', async () => {
    await renderDeviceReady();
    vi.mocked(createDeviceTrip).mockRejectedValueOnce(new Error('NetworkError'));

    await fillAndSubmit();
    const chip = await screen.findByTestId('device-queue-chip');
    const firstUuid = JSON.parse(localStorage.getItem(DEVICE_QUEUE_KEY) as string)[0].client_uuid;

    vi.mocked(createDeviceTrip).mockResolvedValue({
      trip_id: 4711,
      distance_km: 37,
      duplicate: false,
      next_start_km: 128487,
      warnings: [],
    });
    fireEvent.click(within(chip).getByRole('button'));

    await waitFor(() => {
      expect(vi.mocked(createDeviceTrip).mock.calls.at(-1)?.[1].client_uuid).toBe(firstUuid);
    });
    await waitFor(() => expect(screen.queryByTestId('device-queue-chip')).toBeNull());
  });

  it('drops the credential when a save comes back 401', async () => {
    await renderDeviceReady();
    vi.mocked(createDeviceTrip).mockRejectedValue(new DeviceUnpairedError());

    await fillAndSubmit();

    expect(await screen.findByTestId('device-unpaired')).toBeInTheDocument();
    expect(clearStoredToken).toHaveBeenCalled();
  });
});
