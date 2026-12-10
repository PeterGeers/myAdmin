# ZZP quick-entry prefill: "previous trip" is picked by date, not by odometer

> **Backlog candidate, not a spec.** Stays flat in `myBacklog/` until picked up (steering
> [`40-spec-workflow.md`](../../steering/40-spec-workflow.md) §"Spec tree, areas and status").
> **Found:** 2026-12-10, while writing `ZZP/rittenregistratie-device-intake`.

## The definition (now written down)

`ZZP/rittenregistratie` R11 AC 11–14 defines the quick-entry prefill: **From address = the previous trip's
end address, From odometer = the previous trip's end odometer** (vehicle `start_odometer` when the vehicle
has no trips), where **"previous trip" = the vehicle's non-cancelled trip with the highest
`end_odometer`** — the rule the server already uses for gap detection. GPS fills the **To** field only.

## The deviation

`frontend/src/pages/ZZPTripQuick.tsx:215-245` asks for the previous trip with

```ts
getTrips({ vehicle_id: selectedVehicleId, limit: 1 })
```

and `GET /api/zzp/trips` orders by `trip_date DESC, id DESC`
(`backend/src/services/zzp_trip_query_service.py:114`). So the prefill takes **the newest row by date**,
while the server's own continuity rule (`detect_gap`, `:244-271`) takes **the highest `end_odometer`**.

### Reproduction

1. Vehicle with trips: 10-12-2026 end 128 487 km, 12-12-2026 end 128 512 km.
2. Add a **back-dated** trip on 05-12-2026 with end 128 200 km.
3. Open `/zzp/ritten/quick` → **From shows 128 200 km** (the back-dated trip), not 128 512 km.
4. Typing the true reading is then flagged as a gap by `detect_gap`, because the server compares against
   128 512 km — the form and the validator disagree about what "last" means.

### Impact

Cosmetic-to-annoying: a stale/lower From reading and a needless gap warning after any back-dated entry
(corrections, imports, a forgotten trip entered later). No data corruption — the server still validates
and the trip is stored with its own odometer values.

## Fix (small, one place)

Resolve "previous trip" once, correctly, and share it:

1. Backend: `GET /api/zzp/trips?vehicle_id=…&order=odometer_desc&limit=1` **or** a dedicated
   `GET /api/zzp/vehicles/<id>/last-reading` returning `{end_odometer, end_address}` via the existing
   `detect_gap` query. Prefer the endpoint: one query, one definition, also usable by the device context.
2. Frontend: `ZZPTripQuick.tsx` prefill uses that reading instead of the paged trip list.
3. Tests: the reproduction above becomes a test (back-dated trip → From keeps the highest reading), plus
   the no-trips fallback.

**Not** part of `ZZP/rittenregistratie-device-intake`: that spec must not touch `ZZPTripQuick` (its
§0.4/Phase 5.0 forbid it).

### Delivery shape (owner definition, 2026-12-10)

**A change is the whole execution of a spec — requirements to last task — not a hotfix.** So this does
NOT ship as a loose one-hour patch. It graduates into its own spec
(`.kiro/specs/ZZP/quick-entry-prefill-rule/`) and is only "done" when ALL of the following hold:

1. requirements → design → tasks written and signed off;
2. the read endpoint + the `ZZPTripQuick` prefill change implemented **with** their tests (back-dated
   case, no-trips fallback, draft precedence, GPS/presets untouched);
3. end-user docs updated if any wording changes (nl + en);
4. Full Test Suite green on `test`, then promote `test → main` (steering `43`);
5. spec marked `Complete`, archived, `.config.kiro` `status: done`, area README + this backlog entry
   updated.

Until step 5 it is an open change, not a delivered one. That is why the device-intake spec keeps its
hands off `ZZPTripQuick`: one owner per screen, one spec per change.

**Exception (owner, 2026-12-10):** if the owner **explicitly** asks for a specific small change, it may be
delivered directly instead of through a full spec. Even then: it ships with its test, and every spec/doc
that describes the behaviour is updated in the same PR — a direct request shortens the paperwork, it does
not skip the proof.

## Definition of done for this change

| Aspect | Definition |
| --- | --- |
| **The one rule** | "Last reading" of a vehicle = `{end_odometer, end_address}` of its non-cancelled trip with the **highest `end_odometer`**; if the vehicle has no trips → `{vehicle.start_odometer, null}`. Written once, in one place, and referenced by the app prefill *and* the device context endpoint. |
| **Surface changed** | Backend: one read query/endpoint (`detect_gap`'s rule, exposed). Frontend: the 30-line prefill effect in `ZZPTripQuick.tsx:215-245` — it calls that endpoint instead of `getTrips({limit:1})`. |
| **Behaviour before → after** | Fresh form, no back-dated trips: **identical**. Fresh form after a back-dated trip: From shows the true last address/km instead of the back-dated one, and the false gap warning disappears. Restored draft: **identical** (draft still wins). |
| **Proof (tests)** | (a) two trips + one back-dated trip → From = highest `end_odometer` trip's end address/km; (b) vehicle with no trips → `start_odometer`, empty address; (c) restored draft is not overwritten; (d) unchanged: GPS fills **To only**, preset cards still fill From+To, save/validation untouched. |
| **Explicitly NOT changed** | No layout, no labels, no new field, no change to what is saved or how it is validated, no change to `ZZPTrips`/corrections/gap-fill/import/export, no change to the device spec. |
| **Rollback** | Revert two files (the prefill effect + the new endpoint); the old code path (`getTrips limit 1`) is still present in git history. |