# Rittenregistratie (Trip/Mileage Registration)

## Reading Order

1. **requirements.md** — User stories, acceptance criteria, scope decisions
2. **design.md** — Architecture, database schema, API contracts (TODO)
3. **tasks.md** — Phased implementation plan (TODO)

## Status

| Document     | Status                                                     |
| ------------ | ---------------------------------------------------------- |
| Requirements | ✅ Complete (9 active; Req 6 billing superseded)            |
| Design       | ✅ Complete (historical; design §3.3 billing removed)      |
| Tasks        | ✅ Complete (historical; task 10 billing removed)          |

> **Scope note.** Trip billing (`Requirement 6`) was never approved and was removed by
> `rittenregistratie-tax-log-redesign`; `rittenregistratie-billing-teardown-completion-fix`
> finished the code sweep. This area's live requirements are the redesign's. See the banner in
> [`requirements.md`](requirements.md).
>
> **2026-12-27:** the five completed sub-specs that used to live in this folder (quick-entry-gps,
> rittenregistratie-tax-log-redesign, rittenregistratie-billing-teardown-completion-fix,
> trip-import-preview-empty-fix, zzp-quick-trip-silent-save-failure) are archived in
> [`../_archive/`](../_archive/) with `.config.kiro` `status: done`.

## Context

The Rittenregistratie extends the ZZP module with trip/mileage tracking for Dutch freelancers. Key drivers:

- **Belastingdienst compliance** — proving <500 private km/year for business vehicles, or claiming €0.23/km deduction for private vehicles used for business
- **Free-text client note (Klant)** — who a trip was for, with no formal contacts link and no
  billing (the billing model was never approved and has been removed)
- **Standalone access** — accessible at `/Ritten` as well as within the ZZP module

## Key Design Decisions

| Decision            | Choice                                           | Rationale                                                |
| ------------------- | ------------------------------------------------ | -------------------------------------------------------- |
| Scope               | Part of ZZP module + standalone route            | Own trip tables; no contacts or invoice coupling; accessible independently |
| Vehicle types       | Private-for-business + Business (bijtelling)     | Tenant-dependent, both must be supported                 |
| Multiple vehicles   | Yes                                              | Per tenant, each with type designation                   |
| Km rate             | Tax-deduction rate only (`zzp_ritten.default_km_rate`) | The per-client billing rate was removed with the billing model |
| Odometer            | Running total, start value required              | Belastingdienst compliance                               |
| Route presets       | Top X most-used from last 6 months               | X configurable via parameter system                      |
| Invoice integration | None                                             | Trip billing was never approved and was removed (Req 6 superseded) |
| Export              | PDF with required fields, template-based         | Belastingdienst format compliance                        |
| Audit trail         | Full correction history                          | Legal requirement for rittenregistratie                  |
| Mobile              | Mobile-optimized quick-entry web view (PWA-lite) | Same codebase, no native app; fast entry on the road     |

## Change Log

| Date       | Change                                             |
| ---------- | -------------------------------------------------- |
| 2026-07-13 | Requirements document created (12 requirements)    |
| 2026-07-13 | Added Req 11 (mobile quick entry) and Req 12 (GPS) |
| 2026-07-13 | Req 9 removed, Req 12 moved to future, finalized   |
| 2026-07-13 | Design document created                            |
| 2026-12-10 | Trip billing (Req 6) marked superseded/removed; client is the free-text `client_name`; README scope/decisions corrected, design §3.3 + task 10 marked history. |
