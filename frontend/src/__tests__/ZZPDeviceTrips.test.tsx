/**
 * Device-mode tests (B4b — the paired-device edge).
 *
 * The point of this suite: `/zzp/device` renders the **existing** Quick Trip component, so these
 * tests drive the real page through the real shell and assert the three states (unpaired / ready /
 * unpaired-after-401) plus the device-mode behaviours from requirements R5: prefill on open, GPS on
 * **To** only, presets and the app-only Klant field hidden, the offline queue with a manual "send
 * now", and a stable `client_uuid` across a retry.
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
import '../i18n'; // real resources for the shell's copy (nl/en) — assertions still use test ids
import ZZPDeviceTrips from '../pages/ZZPDeviceTrips';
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

const CONTEXT: DeviceContext = {
  vehicle: { id: 3, license_plate: 'BUS-01', start_odometer: 128000 },
  last_end_odometer: 128450,
  last_end_address: 'Hoofdstraat 1, Utrecht',
  tenant_name: 'Testbedrijf BV',
  trip_categories: ['Zakelijk', 'Privé'],
  trip_purposes: ['Klantbezoek'],
};

const storedToken = { token: TOKEN, device_token_id: 11, label: 'Van 1', vehicle_id: 3, expires_at: '' };

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
});

describe('the shell states', () => {
  it('with no token: points at pairing in the app and renders no form', async () => {
    vi.mocked(getStoredToken).mockReturnValue(null);
    render(<ZZPDeviceTrips />);

    expect(await screen.findByTestId('device-unpaired')).toBeInTheDocument();
    expect(screen.queryByText('REGISTREER RIT')).toBeNull();
    expect(getDeviceContext).not.toHaveBeenCalled();
  });

  it('with a token: renders the Quick Trip form for the token’s vehicle', async () => {
    vi.mocked(getStoredToken).mockReturnValue(storedToken);
    vi.mocked(getDeviceContext).mockResolvedValue(CONTEXT);
    render(<ZZPDeviceTrips />);

    expect(await screen.findByTestId('device-vehicle')).toHaveTextContent('BUS-01');
    expect(screen.getByText('REGISTREER RIT')).toBeInTheDocument();
    // The edge is the only data source in device mode — the authenticated services are never called.
    expect(getVehicles).not.toHaveBeenCalled();
    expect(getRoutePresets).not.toHaveBeenCalled();
  });

  it('when the credential is rejected: forgets it and says the device is not paired', async () => {
    vi.mocked(getStoredToken).mockReturnValue(storedToken);
    vi.mocked(getDeviceContext).mockRejectedValue(new DeviceUnpairedError());
    render(<ZZPDeviceTrips />);

    expect(await screen.findByTestId('device-unpaired')).toBeInTheDocument();
    expect(clearStoredToken).toHaveBeenCalled();
  });

  it('when the network is down: offers a retry instead of a broken form', async () => {
    vi.mocked(getStoredToken).mockReturnValue(storedToken);
    vi.mocked(getDeviceContext).mockRejectedValue(new Error('NetworkError'));
    render(<ZZPDeviceTrips />);

    expect(await screen.findByTestId('device-error')).toBeInTheDocument();
  });
});

describe('the form in device mode (R5)', () => {
  const renderReady = async () => {
    vi.mocked(getStoredToken).mockReturnValue(storedToken);
    vi.mocked(getDeviceContext).mockResolvedValue(CONTEXT);
    render(<ZZPDeviceTrips />);
    await screen.findByTestId('device-vehicle');
  };

  it('prefills From from the context on open — never from GPS', async () => {
    await renderReady();

    expect(screen.getByLabelText('Start km-stand')).toHaveValue('128450');
    expect((screen.getByPlaceholderText('Van') as HTMLInputElement).value).toBe(
      'Hoofdstraat 1, Utrecht',
    );
  });

  it('shows no presets and no app-only Klant field (no dead controls)', async () => {
    await renderReady();

    expect(screen.queryByText('Snelkeuze route')).toBeNull();
    expect(screen.queryByLabelText('Klant')).toBeNull();
  });

  it('takes the prefill from the context, never from GPS', async () => {
    // GPS placement itself (To only, never From) is proven for this very component by
    // ZZPTripQuick.gps.test.tsx, which device mode runs unchanged. What device mode must prove is
    // that the *prefill* comes from the scoped context read and that nothing GPS-derived runs on
    // open — so we assert on the wiring rather than re-driving geolocation here.
    await renderReady();

    expect(screen.getByLabelText('GPS-locatie ophalen voor bestemming')).toBeInTheDocument();
    expect(reverseGeocode).not.toHaveBeenCalled();
    expect((screen.getByPlaceholderText('Van') as HTMLInputElement).value).toBe(
      'Hoofdstraat 1, Utrecht',
    );
    expect(screen.getByLabelText('Start km-stand')).toHaveValue('128450');
  });

  const fillAndSubmit = async () => {
    fireEvent.change(screen.getByPlaceholderText('Naar'), { target: { value: 'Klant' } });
    fireEvent.change(screen.getByLabelText('Eind km-stand'), { target: { value: '128487' } });
    // A Chakra Select renders its `placeholder` as a disabled option, not as a placeholder
    // attribute — so the purpose is addressed by role. In device mode the vehicle selector is a
    // read-only line, so the two comboboxes are category and purpose.
    const combos = screen.getAllByRole('combobox');
    fireEvent.change(combos[combos.length - 1], { target: { value: 'Klantbezoek' } });
    fireEvent.click(screen.getByText('REGISTREER RIT'));
  };

  it('saves through the edge — no client_name — and advances the next entry', async () => {
    await renderReady();
    vi.mocked(createDeviceTrip).mockResolvedValue({
      trip_id: 4711,
      distance_km: 37,
      duplicate: false,
      next_start_km: 128487,
      warnings: [],
    });

    fireEvent.change(screen.getByPlaceholderText('Naar'), { target: { value: 'Klant' } });
    fireEvent.change(screen.getByLabelText('Eind km-stand'), { target: { value: '128487' } });
    const combos = screen.getAllByRole('combobox');
    fireEvent.change(combos[combos.length - 1], { target: { value: 'Klantbezoek' } });
    fireEvent.click(screen.getByText('REGISTREER RIT'));

    await waitFor(() => expect(createDeviceTrip).toHaveBeenCalled());
    const [token, payload] = vi.mocked(createDeviceTrip).mock.calls[0];
    expect(token).toBe(TOKEN);
    expect(payload).toMatchObject({
      start_address: 'Hoofdstraat 1, Utrecht',
      end_address: 'Klant',
      start_odometer: 128450,
      end_odometer: 128487,
      trip_category: 'Zakelijk',
      trip_purpose: 'Klantbezoek',
    });
    expect(payload.client_uuid).toMatch(/^[0-9a-f-]{36}$/i);
    // The app-only field is never sent by the device path (the edge refuses it anyway).
    expect(payload).not.toHaveProperty('client_name');
    // The next entry starts where this one ended.
    await waitFor(() => expect(screen.getByLabelText('Start km-stand')).toHaveValue('128487'));
  });

  it('queues the entry on a network failure and shows the count plus "send now"', async () => {
    await renderReady();
    vi.mocked(createDeviceTrip).mockRejectedValue(new Error('NetworkError'));

    await fillAndSubmit();

    expect(await screen.findByTestId('device-queue-chip')).toBeInTheDocument();
    const queued = JSON.parse(localStorage.getItem(DEVICE_QUEUE_KEY) as string);
    expect(queued).toHaveLength(1);
    // One uuid, used both as the queue key and inside the payload — a retry cannot double-book.
    expect(queued[0].client_uuid).toEqual(queued[0].input.client_uuid);
  });

  it('retries a queued entry with the SAME client_uuid when "send now" is pressed', async () => {
    await renderReady();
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
    await renderReady();
    vi.mocked(createDeviceTrip).mockRejectedValue(new DeviceUnpairedError());

    await fillAndSubmit();

    expect(await screen.findByTestId('device-unpaired')).toBeInTheDocument();
    expect(clearStoredToken).toHaveBeenCalled();
  });
});



