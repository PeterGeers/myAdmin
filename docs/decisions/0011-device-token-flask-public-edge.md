# ADR 0011 — Device credential on a Flask public edge: a second deliberate exception to verified-JWT-only, create-only, scoped to the paired phone

- Status: Accepted
- Date: 2026-12-11
- Relates to: ADR 0004 (verified-JWT-only per-issuer JWKS verification — **this is the second
  deliberate exception**, the first being ADR 0008's token-less SAM intake), ADR 0005 (MySQL is the
  system of record — device trips are ordinary `zzp_trips` rows), ADR 0008 (public unauthenticated
  intake on the SAM *edge* — same intent, different plane and a stronger credential here). Introduced
  by spec `.kiro/specs/ZZP/_archive/rittenregistratie-device-edge/` (B4b; `requirements.md` R1–R10,
  `design.md` §3/§5/§7), consuming the credential of `.kiro/specs/ZZP/_archive/rittenregistratie-device-intake/`
  (B2).

## Context

Session-hardening issue **A3**: road-trip capture was login-bound. Issue **A1** then shipped a
60-minute idle sign-out with a 24-hour ceiling — correct for an unattended desktop, but it means a
driver's phone session dies mid-shift, exactly when they need to record a trip. The product answer is
a **paired phone that writes a trip without a session**.

**B2** minted the credential for that: an opaque `zzpd_v1_…` token, high-entropy, stored **only** as a
SHA-256 hash, one active row per vehicle, revocable and expiring (180 days). B2 deliberately shipped
**no public route** — until something consumes it, a paired phone holds a key nothing accepts.

**B4b** is that consumer. Two constraints shaped it:

1. **The Flask plane has no API Gateway.** The SAM fence of ADR 0008 (a token-less public endpoint
   behind edge rate limits and a separate writer) does not exist here; whatever protection the edge
   has must live *inside* the process.
2. **Trip validation must not fork.** `TripService`/`TripCrudService` own field configuration,
   category/purpose lists, vehicle ownership, the odometer rule, the gap rule and the audit trail. A
   second writer would drift from the app, and drift here means tax evidence.

ADR 0004 (verified JWT only) and its first exception (ADR 0008, the SAM intake) leave this case open:
a phone with no session, needing to write into the same ledger.

## Decision

**A second deliberate exception to ADR 0004, scoped to one route family on the Flask plane.**

1. **Surface.** `/api/public/zzp/*` — exactly two routes: `GET …/trips/context` (a scoped prefill read)
   and `POST …/trips` (create). Authenticated **only** by the `X-Device-Token` header: never a query
   parameter, cookie or body field. Missing, malformed, unknown, revoked and expired tokens all answer
   **one identical `401`** body — no oracle. Scopes are enforced per route.
2. **Identity from the credential.** The token resolves tenant, vehicle and label; the body can never
   carry identity (`administration`, `created_by` are refused, not ignored). It **may** name a vehicle
   (`vehicle_id`) or the Klant note (`client_name`) — the vehicle only when the token's administration
   owns it, which the edge checks. The row records `created_by = 'device:<label>'`.
   *(Amended 2026-12-11: the device posts the same body as the app — see point 8.)*
3. **Create-only + one read.** No listing, no edits, no export, no delete. Blast radius of a leaked
   credential is "extra rows, reviewable" — never silent edits to tax evidence.
4. **Idempotent by `client_uuid`.** A phone in a tunnel retries; `UNIQUE(administration, client_uuid)`
   makes the replay answer `200` with the **same** `trip_id` instead of double-booking kilometres.
5. **One validation path.** The write goes through `TripService.create_trip(…)`, the same code the app
   uses. Gap detection is reported as a warning, never a block.
6. **Distinguishable and auditable.** `source='device'` on the row and a dedicated audit action
   `device_create` (the `zzp_trip_audit.action` ENUM was *appended to*, never reordered).
7. **Throttled per token and per IP — and the limit is per process.** `shared_limiter` is `memory://`
   and production is a single waitress process, so this is stated as a limitation, not sold as a
   global rate limit. Redis or an edge rule is the follow-up **if replicas appear**.
8. **The phone renders the app's own screen — the same fields, not a reduced copy.** The driver opens
   the app's own `/zzp/ritten/quick`; with a device token and no session the page renders there with the
   device credential (`/zzp/device` redirects). Presets, the Klant field and the vehicle selector render
   in both modes — parity approved 2026-12-11 — and a test asserts both modes expose the same controls.
   *(Earlier text said `/zzp/device`, outside `AuthProvider`: the URL moved; the rule stands.)*
9. **The credential is dropped on a `401`**, and the driver is sent back to the app to pair again.
   Nothing is silently retried with a credential the edge has stopped accepting.

## Rationale

- **Why not a long-lived Cognito session on the phone?** That is precisely the risk A1/A2 exist to
  remove: a bearer secret for days on a device that is handed over, backed up and screen-captured. A
  narrow, scoped, revocable credential with a `device_create` audit trail is the smaller secret.
- **Why not the SAM edge (ADR 0008's shape)?** It would mean a second writer into MySQL plus an API
  Gateway for rate limiting, to serve a handful of cheap create calls — and it would put trip
  validation in a second place. The Flask plane already owns that logic.
- **Why reject unknown body keys instead of ignoring them?** Silent acceptance is how a client smuggles
  a field through. Identity keys stay refused; the fields the screen actually renders (`client_name`,
  `vehicle_id`) are whitelisted **and** validated, so parity never becomes a free-for-all.
- **Why the same screen rather than a second page?** Duplicated forms drift; the driver was promised
  "the Quick Trip app". One form, one regression surface.
- **Why keep the app's idle policy untouched?** A laptop left open in an office is not a phone in a
  car. The device credential covers the second case; the policy covers the first.

## Consequences

- **Accepted, and stated in the spec:** a public Flask surface exists, and its throttling is
  `memory://` per process until replicas appear. The design records this as a known limitation.
- Two routes carry an explicit justification in `tests/api/test_route_auth_coverage.py` (the S2 T6
  guard); ADR 0004 still governs every other route, and a third exception needs its own ADR.
- The audit ENUM gained a value (`device_create`) — additive, appended, instant; reviewers can now
  separate device writes from in-app ones.
- `ZZP/rittenregistratie` Requirement 11 AC 7 and AC 9 were amended: the mobile entry point is the
  Quick Trip screen, reachable **either** through the app (Cognito + idle policy) **or** on a paired
  device (no session, device credential).
- A revoked or expired credential writes nothing: the edge fails closed, and a queued entry stays
  queued until the driver re-pairs.

## Related

- Specs: `.kiro/specs/ZZP/_archive/rittenregistratie-device-edge/` (this exception),
  `.kiro/specs/ZZP/_archive/rittenregistratie-device-intake/` (the credential),
  `.kiro/specs/Common/_archive/app-session-idle/` (the idle policy that created the need),
  `.kiro/specs/myBacklog/_archive/session-hardening.md` (§B.2, A3).
- Runbooks: `docs/runbooks/zzp-device-tokens.md` (credential) and
  `docs/runbooks/flask-mysql-resource-posture.md` (the process/pool facts behind §7).
- Steering: `22-authentication.md` (the surface and its scopes), `30`/`31` (the public route family and
  its per-process throttle).
