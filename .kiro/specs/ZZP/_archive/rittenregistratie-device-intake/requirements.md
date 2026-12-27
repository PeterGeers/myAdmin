# B2 — Device pairing (paired phone credential)

**Status:** Complete (shipped 2026-12-12 in PR #378; archived 2026-12-27) · owner scope: **B2 only** (session-hardening §B.2) · open items: §9
**Trigger:** `.kiro/specs/myBacklog/_archive/session-hardening.md` **§B.2**, issue **A3**
**Delivers:** a phone can be **paired once** from the authenticated app and holds a revocable
credential; nothing else changes in the app.

## 0. Scope

**In scope (B2):** mint a device credential, pair the device *on the device itself*, store it locally,
list it, revoke it, and record the change in the schema + docs + tests.

**Out of scope — deferred, not forgotten:**

| Deferred | Where it belongs |
| --- | --- |
| Login-free **trip writing** (`POST /api/public/zzp/trips`) | **B4b** — its own spec |
| Scoped **context** read (van + last reading) | B4b |
| The `/zzp/device` phone page + offline queue | B4b |
| `zzp_trips.client_uuid` / `source` columns | B4b (idempotency belongs with the writer) |
| ADR `0011` (public-edge exception to ADR 0004) | B4b — the exception only exists once a public edge exists |
| `ZZP/rittenregistratie` R11 AC 7 / AC 9 amendment | B4b — the road entry point does not change in B2 |

**No business logic of the current implementation is touched.** B2 adds rows in a new table and a
small authenticated surface; the trip ledger, its validation, gap rule, audit trail, permissions and
`ZZPTripQuick` stay exactly as they are.

## 1. Locked decisions

| # | Decision | Why |
| --- | --- | --- |
| **D1** | Token is opaque, high-entropy, **stored only as a SHA-256 hash** | a DB dump must not yield usable credentials |
| **D2** | **Self-pairing on the device**: minted from the authenticated session on the phone itself; no QR, no code, no second screen | the secret never crosses a screen; simplest flow (owner, 2026-12-10) |
| **D3** | The token is **not a session**: no roles, no app access, no self-refresh | it must never become a weaker second door |
| **D4** | Revocation is immediate and admin-driven (`revoked_at`), no undelete | lost/stolen phone |
| **D5** | Bound to **one administration + one vehicle + one label** | same tenant rule as the rest of the app (SEC-3) |

## 2. R1 — Device credential

**User story:** As a ZZP user, I want my phone to hold a credential that names my van and tenant, so a
lost phone can be shut off without touching my account.

1. THE system SHALL store a device token **only as a SHA-256 hash** (`token_hash`), never in plaintext,
   and SHALL return the plaintext exactly once — in the mint response.
2. THE token SHALL carry ≥ 256 bits of CSPRNG entropy with the prefix `zzpd_v1_`.
3. THE row SHALL be bound to one `administration`, one `vehicle_id`, one `created_by` (the user who
   paired) and one `label`.
4. THE row SHALL carry `scopes` (JSON). B2 mints `["trips:create"]`; **B4b extended it to
   `["trips:create", "context:read"]` (2026-12-11)** so a paired phone can prefill the form — the
   public edge enforces one scope per route (`context:read` for the prefill read, `trips:create` for
   the create). A token minted before that date keeps working for create only.
5. A token SHALL be usable only while `revoked_at IS NULL` AND `expires_at > NOW()`.
6. `last_used_at` SHALL be maintained once B4b consumes the token; in B2 it stays `NULL`.
7. THE plaintext token SHALL never appear in logs, audit rows, error envelopes or any GET response —
   only `token_prefix` (e.g. `zzpd_v1_xxxxxxxxx`) is displayable and loggable.
8. THE default lifetime SHALL be **180 days**, renewable only by pairing again.

## 3. R2 — Pairing, performed from the myAdmin app on the device

**User story:** As a ZZP user, I open the myAdmin app **on my phone, already logged in**, and pair that
same phone in one action — so afterwards the phone holds a credential of its own.

1. Pairing SHALL happen **inside the authenticated myAdmin app, on the device that is being paired**,
   by the user who is logged in there. There is NO separate pairing page, NO QR, NO code, NO second
   device, and NO new login step.
2. THE entry point SHALL be an **additional button on the existing Rittenregistratie tab**
   (`frontend/src/pages/ZZPTrips.tsx`) — e.g. "Apparaat koppelen" next to the existing actions — opening
   a small panel with the paired-device list + revoke. The quick-entry page (`ZZPTripQuick.tsx`) SHALL
   NOT be modified: its GPS/prefill/presets stay exactly as they are.
3. THE action SHALL name the device (label, default e.g. "Mijn telefoon") and the vehicle, then call the
   mint endpoint (`zzp_crud` + `@tenant_required()` + `@module_required("ZZP")`), which creates a fully
   active row and returns the plaintext token **once**.
4. THE app SHALL store `{token, device_token_id, label, vehicle_id, expires_at}` in
   `localStorage['myadmin.zzp.deviceToken.v1']` and SHALL confirm in place: device, van, expiry, and
   where to revoke it.
5. **One active device per vehicle.** WHEN the chosen vehicle already has an active device, THE app SHALL
   say which device it is (label + prefix) and ask for confirmation before replacing it; on confirm, THE
   system SHALL revoke that active device **first** and then mint the new one. The replaced row is kept
   (history), and the old phone stops working immediately — that is also how a lost phone is replaced,
   without an administrator.
6. WHEN a token for **this browser** is already stored locally, pairing SHALL also revoke that one, so no
   orphan credential is left behind.
7. THE mint SHALL be rate-limited per user (default **10 per hour**) and SHALL refuse an inactive
   vehicle or one outside the caller's tenant.
8. THE action SHALL be reversible on the same page: "Koppeling opheffen" revokes the row and clears the
   local key (steering `32`: no hidden destructive action).
9. Pairing in the browser SHALL extend to the **installed PWA** automatically (same origin, same
   `localStorage`) — no second step.

## 4. R3 — Management and audit

**User story:** As a ZZP user, I want to see the paired devices and revoke one, so a lost phone stops
being a credential immediately.

1. THE authenticated app SHALL list devices per tenant: label, vehicle, paired date, expiry, state
   (active / revoked / expired).
2. THE list SHALL offer **Revoke** behind a confirmation dialog (steering `32`).
3. WHEN a device is revoked, THE next use of its token SHALL fail and the row SHALL leave the active
   list; revoking twice SHALL be idempotent.
4. Revocation SHALL record `revoked_at` + `revoked_by` (who, when) — part of the evidence story.
5. THE system SHALL enforce a per-tenant cap of active devices (`zzp_ritten.max_devices`, default **5**).

## 5. R4 — Data model (additive only)

1. ONE new table `zzp_device_tokens` (see `design.md` §2). No existing table, column, query, validation
   rule, audit action or permission changes.
2. THE migration SHALL be additive and idempotent, with a documented rollback and a
   `SCHEMA_CHANGES.md` entry.
3. `zzp_trips`, `zzp_trip_audit`, `zzp_vehicles` SHALL NOT be altered by B2.

## 6. R5 — Security of the pairing surface

1. All four calls SHALL require `@cognito_required(["zzp_crud"])` + `@tenant_required()` +
   `@module_required("ZZP")`; there is **no** public route in B2.
2. THE plaintext token SHALL exist only in the mint response; it SHALL never be logged, audited,
   returned by a list, or stored server-side.
3. THE mint SHALL be rate-limited per user; the calls SHALL return the standard error envelope and SHALL
   NOT reveal whether a token exists.
4. THE device token SHALL NOT authenticate any existing `/api/zzp/*` route — those keep ignoring it.

## 7. R6 — Documentation

1. The admin-facing docs (nl + en) SHALL explain what pairing is, what it can and cannot do *in this
   release*, and how to revoke.
2. Because B2 ships the credential **before** its consumer (B4b), the manual SHALL NOT promise login-free
   trip entry in B2 alone; B4b (its consumer) ships in the same combined release, so the button is visible
   (no flag, §9).

## 8. R7–R8 — Testing and delivery

1. Unit + API tests SHALL cover: mint (hash stored, plaintext once), revoke idempotency, cap, permissions,
   module gate, tenant isolation, list shape (no hash, no token), re-pair revokes the old row.
2. Frontend tests SHALL cover: pair → stored key + confirmation, re-pair replaces, unpair clears, list +
   revoke dialog.
3. Delivery per steering `43`: PR gate on the branch, Full Test Suite on `test`, promote `test → main`,
   then archive this spec.

## 9. Decisions taken and the one real open item

**Decided (owner, 2026-12-10):** token lifetime **180 days** · max **5** active devices per tenant ·
scopes `["trips:create"]` · revoke records `revoked_at`/`revoked_by` only (no audit row).
**Amended 2026-12-11 by B4b:** the minted scopes are now `["trips:create", "context:read"]` — the
paired phone needs the read to prefill, and the public edge checks one scope per route (R1.4 above).

These were parameters with obvious defaults, not design questions — recorded so nobody re-opens them.

### Release: B2 ships together with its consumer

B2 mints the credential; **B4b** is the endpoint that uses it. The owner's rule is **one combined
`test → main`** for the whole session-hardening programme, and B4b belongs to it — so both reach
production in the same change and **no feature flag is needed**: the pairing button is visible and works
from day one. If B4b ever slips out of that release, the button is hidden behind `VITE_ZZP_DEVICE_PAIRING`
(off) — an instruction for that case, not a question.
