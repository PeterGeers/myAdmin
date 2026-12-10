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
§0.4/Phase 5.0 forbid it). This is a 1-hour change on the app side, best done *before* the device page so
both read the same rule from the same place.