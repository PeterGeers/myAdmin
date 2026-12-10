/**
 * Static / smoke assertions that lock in the tax-log redesign's *absences*.
 *
 * Feature: rittenregistratie-tax-log-redesign — these tests protect the redesign
 * from silently regressing by reading the real source files (not mocked modules)
 * and asserting on their textual content. They are deliberately
 * terminal-/render-free: no component is mounted, nothing is fetched, so the run
 * cannot hang.
 *
 * Coverage:
 *   - Req 5.3 — no hardcoded km_rate / 0.23 anywhere in the trip UI or trip service.
 *   - Req 5.5 — the frontend `Trip` type declares no billing-related fields and
 *               HAS the free-text `client_name` field.
 *   - Req 5.6 — the out-of-scope TimeTracking feature keeps its time-entry
 *               invoicing surface (ZZPTimeTracking, ZZPInvoices, the time-entry
 *               helpers in zzpInvoiceService). The *trip*-side billing helper
 *               (`createInvoiceFromTrips`) is part of the removed
 *               Trip_Billing_Model and is asserted absent — from the service file,
 *               from the `trips.*` locale namespaces, and from the trip module.
 *
 * The trip-billing teardown is complete: nothing here may reference a
 * billable/billed/invoice-from-trips concept. Billing is not an authenticated
 * trip operation that "stays behind" the routes — it does not exist at all.
 *
 * Follows .kiro/steering/33-frontend-testing.md (Vitest + jsdom). Mirrors the
 * "static source check" pattern already used in ZZPTrips.test.tsx.
 */

import fs from 'fs';
import path from 'path';
import { describe, it, expect } from 'vitest';

// All paths are resolved relative to this test file (frontend/src/__tests__).
const readSource = (relFromThisFile: string): string =>
  fs.readFileSync(path.resolve(__dirname, relFromThisFile), 'utf-8');

// ---------------------------------------------------------------------------
// Trip-module surface files that must stay billing-free.
// Trip UI: ZZPTrips, ZZPTripQuick, ZZPTripImport, TripModal. Trip service:
// tripService. (Paths are relative to frontend/src/__tests__.)
// ---------------------------------------------------------------------------
const TRIP_UI_AND_SERVICE_FILES: Record<string, string> = {
  'ZZPTrips.tsx': '../pages/ZZPTrips.tsx',
  'ZZPTripQuick.tsx': '../pages/ZZPTripQuick.tsx',
  'ZZPTripImport.tsx': '../pages/ZZPTripImport.tsx',
  'TripModal.tsx': '../components/zzp/TripModal.tsx',
  'tripService.ts': '../services/tripService.ts',
};

// ---------------------------------------------------------------------------
// Req 5.3 — no hardcoded km_rate (previously 0.23) anywhere in the trip UI or
// trip service. We match the identifier `km_rate` and the literal rate 0.23.
// ---------------------------------------------------------------------------
describe('Req 5.3 — no km_rate / 0.23 in trip UI or trip service', () => {
  for (const [label, rel] of Object.entries(TRIP_UI_AND_SERVICE_FILES)) {
    it(`${label} contains no km_rate identifier`, () => {
      const src = readSource(rel);
      expect(src).not.toContain('km_rate');
    });

    it(`${label} contains no hardcoded 0.23 km-rate literal`, () => {
      const src = readSource(rel);
      // Match the bare numeric literal 0.23 (not part of a longer number such as
      // 0.234 or 10.23). A hardcoded km rate would appear as `0.23`.
      expect(src).not.toMatch(/(?<![\d.])0\.23(?![\d])/);
    });
  }
});

// ---------------------------------------------------------------------------
// Req 5.2 / 5.4 — the trips page must not import or invoke the billing
// operations, and the trip service must not re-export them. (Migrated here from
// ZZPTrips.test.tsx, which previously duplicated this static grep inside a heavy
// full-page render test — see that file's slimming. These checks mount nothing.)
// ---------------------------------------------------------------------------
describe('Req 5.2 / 5.4 — no billing imports/usage in the trips page or service', () => {
  it('ZZPTrips.tsx neither imports nor references createInvoiceFromTrips / getUnbilledTrips', () => {
    const src = readSource('../pages/ZZPTrips.tsx');
    expect(src).not.toContain('createInvoiceFromTrips');
    expect(src).not.toContain('getUnbilledTrips');
    expect(src).not.toContain('is_billable');
    expect(src).not.toContain('is_billed');
    expect(src).not.toContain('contact_id');
  });

  it('tripService.ts exposes no createInvoiceFromTrips or getUnbilledTrips', () => {
    const src = readSource('../services/tripService.ts');
    expect(src).not.toContain('createInvoiceFromTrips');
    expect(src).not.toContain('getUnbilledTrips');
  });
});

// ---------------------------------------------------------------------------
// Req 5.5 — the frontend `Trip` type declares no billing fields and HAS
// client_name. We read the type source and inspect the `Trip` interface block
// specifically, so unrelated interfaces in the same file (e.g. TripFilters,
// RoutePreset) do not create false positives/negatives.
// ---------------------------------------------------------------------------
describe('Req 5.5 — Trip type: no billing fields, has client_name', () => {
  const typesSrc = readSource('../types/zzpTrips.ts');

  // Isolate the `export interface Trip { ... }` block.
  const tripBlockMatch = typesSrc.match(/export interface Trip\s*\{([\s\S]*?)\n\}/);

  it('has an identifiable Trip interface block', () => {
    expect(tripBlockMatch).not.toBeNull();
  });

  const tripBlock = tripBlockMatch ? tripBlockMatch[1] : '';

  it('declares client_name on the Trip type', () => {
    expect(tripBlock).toMatch(/\bclient_name\b/);
  });

  it.each([
    'contact_id',
    'contact',
    'is_billable',
    'is_billed',
    'invoice_id',
  ])('Trip type does not declare billing field %s', (field) => {
    // Field declarations look like `  <field>?: ...` or `  <field>: ...`.
    const fieldDecl = new RegExp(`^\\s*${field}\\??\\s*:`, 'm');
    expect(tripBlock).not.toMatch(fieldDecl);
  });

  // Req 5.5 (cont.) — the TRIP-LIST FILTER type must also be billing-free. The
  // redesigned trips list has no contact/billed filter, so TripFilters must not
  // carry `contact_id` or `is_billed`. (These leftovers survived the Sunday
  // redesign because the earlier check only inspected the `Trip` interface; this
  // closes that blind spot.)
  const filtersBlockMatch = typesSrc.match(/export interface TripFilters\s*\{([\s\S]*?)\n\}/);

  it('has an identifiable TripFilters interface block', () => {
    expect(filtersBlockMatch).not.toBeNull();
  });

  const filtersBlock = filtersBlockMatch ? filtersBlockMatch[1] : '';

  it.each(['contact_id', 'is_billed', 'is_billable'])(
    'TripFilters does not declare billing filter %s',
    (field) => {
      const fieldDecl = new RegExp(`^\\s*${field}\\??\\s*:`, 'm');
      expect(filtersBlock).not.toMatch(fieldDecl);
    },
  );

  // Req 5.5 (cont.) — RoutePreset is a live quick-entry feature, but the redesign
  // severed the trip module from the formal `contacts` table (trips now carry the
  // free-text `client_name` instead). A preset must therefore NOT carry a
  // `contact_id` FK into the contacts table — no consumer reads it, and keeping it
  // would re-introduce the formal-contact coupling the redesign removed.
  const presetBlockMatch = typesSrc.match(/export interface RoutePreset\s*\{([\s\S]*?)\n\}/);

  it('has an identifiable RoutePreset interface block', () => {
    expect(presetBlockMatch).not.toBeNull();
  });

  const presetBlock = presetBlockMatch ? presetBlockMatch[1] : '';

  it('RoutePreset does not declare a contact_id FK into the contacts table', () => {
    expect(presetBlock).not.toMatch(/^\s*contact_id\??\s*:/m);
  });
});

// ---------------------------------------------------------------------------
// Req 5.6 — the TimeTracking feature keeps its OWN surface (time-entry
// invoicing). A static source read cannot prove the git diff is empty, but it
// CAN prove those files were not gutted. The *trip*-side helpers are the
// opposite: they belong to the removed Trip_Billing_Model and must be gone even
// when they live in a shared file (zzpInvoiceService).
// ---------------------------------------------------------------------------
describe('Req 5.6 — TimeTracking time-entry surface intact', () => {
  it('ZZPTimeTracking.tsx still wires up time-entry invoicing', () => {
    const src = readSource('../pages/ZZPTimeTracking.tsx');
    // Imports and invokes the time-entry → invoice action.
    expect(src).toContain("from '../services/zzpInvoiceService'");
    expect(src).toContain('createInvoiceFromTimeEntries');
    // Core time-tracking data wiring.
    expect(src).toContain('getTimeEntries');
    expect(src).toContain('getTimeSummary');
    // Billable concept retained in the (out-of-scope) time-tracking surface.
    expect(src).toContain('is_billable');
  });

  it('ZZPInvoices.tsx still wires up the invoices surface', () => {
    const src = readSource('../pages/ZZPInvoices.tsx');
    expect(src).toContain("from '../services/zzpInvoiceService'");
    expect(src).toContain('getInvoices');
    expect(src).toContain('copyLastInvoice');
    expect(src).toContain('InvoiceStatusBadge');
  });

  it('zzpInvoiceService.ts keeps its invoice + time-entry surface', () => {
    const src = readSource('../services/zzpInvoiceService.ts');
    for (const sym of [
      'getInvoices',
      'getInvoice',
      'createInvoice',
      'copyLastInvoice',
      'createInvoiceFromTimeEntries',
    ]) {
      expect(src).toContain(sym);
    }
  });

  it('zzpInvoiceService.ts exposes no trip-billing helper', () => {
    const src = readSource('../services/zzpInvoiceService.ts');
    // createInvoiceFromTrips / CreateInvoiceFromTripsInput are part of the
    // removed Trip_Billing_Model. The backend route they posted to
    // (POST /api/zzp/invoices/from-trips) is unregistered, so the helper is
    // dead code that would 404 — it must not survive in the shared service.
    expect(src).not.toContain('createInvoiceFromTrips');
    expect(src).not.toContain('CreateInvoiceFromTripsInput');
    expect(src).not.toContain('/from-trips');
  });
});

// ---------------------------------------------------------------------------
// Req 5.6 (cont.) — the trip locale namespace carries no billing surface.
// `trips.*` is the trip module's namespace; a billing/invoice label there is a
// live pointer to a removed feature and would tempt a reintroduction. The
// separate `timeTracking.*` namespace legitimately keeps its billing keys.
// ---------------------------------------------------------------------------
describe('Req 5.6 — trip locale strings carry no billing surface', () => {
  const locales = {
    en: '../locales/en/zzp.json',
    nl: '../locales/nl/zzp.json',
  } as const;

  for (const [label, rel] of Object.entries(locales)) {
    const trips = JSON.parse(readSource(rel)).trips as Record<string, unknown>;

    it(`${label}: trips namespace has no billing/invoice block`, () => {
      expect(trips.billing).toBeUndefined();
      expect(trips.invoice).toBeUndefined();
    });

    it(`${label}: trips.labels has no billable/billed/kmRate/amount keys`, () => {
      const labels = trips.labels as Record<string, unknown>;
      for (const key of ['billable', 'billed', 'kmRate', 'amount']) {
        expect(labels[key]).toBeUndefined();
      }
    });

    it(`${label}: trips.status has no billed/unbilled/billable keys`, () => {
      const status = trips.status as Record<string, unknown>;
      for (const key of ['billed', 'unbilled', 'billable']) {
        expect(status[key]).toBeUndefined();
      }
    });
  }
});
