# Session Hardening — issues, fixes, background (v3)

> **ARCHIVED 2026-12-27 — the programme has shipped.** Historical changelog; moved from `myBacklog/`
> into `myBacklog/_archive/` (steering [`40-spec-workflow.md`](../../../steering/40-spec-workflow.md)
> §"Spec tree, areas and status").
>
> **Shipped:** **A1/A5** → `Common/_archive/app-session-idle` (PR #388) · **A2/A4** →
> `Common/Cognito/cognito-token-hardening` (ADR 0012; production promote PR #398) · **B2/B4b** →
> `ZZP/_archive/rittenregistratie-device-intake` + `-device-edge` (PR #378). **§B.3** continues as the
> still-active spec `Common/flask-mysql-resource-posture`.
> **v3 is a readability rewrite of v2.3:** **§A** = issues that need a fix, **§B** = solutions + which
> kind of spec, **§C** = background/provenance. No new analysis; every fact keeps its date and
> `file:line` refs.
>
> **Already decided (owner, 2026-12-10):** ZZP trips do **not** migrate to SAM (§C.4.6). Login-free
> road capture stays on the **Flask** plane as a paired-device credential (§B.2). A 60-minute idle
> logout does **not** reduce Railway memory — that is A4, a different fix (§B.3).

## A. Issues that need a fix

| # | Issue | Severity | Fix plane / owner |
| --- | --- | --- | --- |
| **A1** | An unattended/shared device keeps a live session for days | High (access) | frontend |
| **A2** | The persisted refresh token is a bearer secret (30 d, no MFA) | High (security) | infrastructure + identity |
| **A3** | Road trip capture is login-bound; idle logout would break it | Medium (product) | ZZP module |
| **A4** | "Backend/MySQL use a lot of memory because sessions stay open" | Medium (ops, misattributed) | backend |

A1–A3 are session/identity issues with different fixes. **A4 is the memory complaint** — it is real,
but it is **not** caused by sessions, so A1/A2 will not move it.

### A1 — An unattended device keeps a live session for days

- Reopening myAdmin after days goes straight in; the next person at the keyboard *is* the logged-in
  user. Tokens live in **`localStorage`** (default Amplify storage, no override), so they survive tab
  close and browser restart.
- **There is no idle logic anywhere:** zero hits for idle/inactivity/timeout in
  `frontend/src/context/AuthContext.tsx` + `frontend/src/services/authService.ts`. The only logout is
  the explicit `AuthContext.logout()` → `signOut()` (`AuthContext.tsx:147-155`); the gate is
  `if (!isAuthenticated && !loading) return <Login/>` (`frontend/src/App.tsx:126-128`).
- **60-minute tokens are not a 60-minute idle timeout.** `fetchAuthSession()`
  (`authService.ts:173-175`) silently trades the 30-day refresh token for fresh 60-minute tokens, and
  `isAuthenticated()` (`:396-410`) is a point-in-time `exp` check, not an activity check. A closed tab
  never fires a client timer — which is exactly the reported case ("after days").
- **Lever:** frontend only; there is no server-side session to expire (§C.2.3).

### A2 — The persisted credential is a bearer secret

- `infrastructure/cognito.tf`: refresh token **30 days**, access/id **60 min** (`:212-214`); public
  client without secret (`:184`); **`mfa_configuration = "OFF"`** (`:122`); **no
  `device_configuration`** block (so "remember this phone" has no existing mechanism).
- Anyone who can read the stored refresh token (XSS, malware, a stolen device, browser sync) can mint
  fresh tokens from anywhere, without the app. **An idle timer does not revoke a token that was already
  exfiltrated**; only a shorter refresh lifetime, server-side revocation, or a second factor binds it.
  That is the real security issue, and it is *not* what "60-minute idle logout" fixes.
- `signOut()` semantics (installed Amplify 6.16) decide which idle action is correct: **default
  `signOut()`** runs `clientSignOut` and revokes *this session's* refresh token server-side;
  **`signOut({ global: true })`** runs GlobalSignOut and revokes *every* session of the user
  (`.../apis/signOut.mjs`; `.../types/inputs.d.ts:29-34`).
- **Lever:** Cognito/Terraform + an identity project — not the Flask backend.

### A3 — Road trip capture is login-bound, and idle logout would break it

- `/zzp/ritten/quick` is a page **inside** the authenticated app (`frontend/src/appPages.tsx:98` →
  `App.tsx:469-476`); its calls are `authenticatedGet/Post` → `Authorization: Bearer <idToken>` +
  `X-Tenant` (`frontend/src/services/tripService.ts:6-13` → `apiService.ts:74-85`). Every Flask trip
  route is triple-decorated `@cognito_required(["zzp_crud"]) + @tenant_required() +
  @module_required("ZZP")` (`backend/src/routes/zzp_trip_routes.py:49-51, 66-68, 84-86, 104-106,
  126-128, 167-169`).
- **A shipped requirement says the opposite of A1:** R11 AC 9 — *"THE system SHALL retain full Cognito
  authentication on mobile (persistent session)"*
  (`.kiro/specs/ZZP/rittenregistratie/requirements.md:236`), and R11 AC 7 wants an installable PWA
  (`:228-235`). So login-free road capture is a **product change** that supersedes R11.7/R11.9, not a
  design preference.
- **The data is tax evidence.** `zzp_trips` + `zzp_trip_audit`
  (`backend/src/services/zzp_trip_service.py:84-106`) are Belastingdienst evidence: odometer
  continuity, an audit trail, no silent edits. An **anonymous** public writer (the application-form
  model) would let anyone pollute a tenant's tax evidence. The fix is a **credential**, not anonymity:
  a per-device, revocable, tenant+vehicle-scoped token minted by an authenticated pairing step.
  "No login" then means "no login **after pairing**".
- **Interaction:** a 60-minute idle logout on the app as it stands logs a driver out mid-shift.
  Resolve it with a route policy (§B.1) or by moving road capture to the device path (§B.2).

### A4 — "The Railway backend/MySQL use a lot of memory because sessions stay open"

The observation is right; the attribution is wrong. Measured on production, 2026-12-10 (read-only
`backend/scripts/railway-db.sh` queries + the public `GET /api/health`):

| Probe | Result | Meaning |
| --- | --- | --- |
| `information_schema.processlist` | **35** sessions from the backend's private address, all `Sleep`, `db=finance`, `Time` 867–875 s; re-sampled 10 min later 1157–1158 s (same 35, advanced in lockstep) | one pool, opened at process start, untouched since |
| `Max_used_connections` / `Threads_connected` | **71** peak / **37** at sample | 71 ≈ two instances × 35 during a deploy overlap |
| `@@max_connections` / `@@wait_timeout` | `151` / `28800` (8 h) | the server would hold them 8 h; the **client pool never closes them** |
| `@@innodb_buffer_pool_size` (4 instances) | **1 GB** | the dominant MySQL memory item — a configured cache, not sessions |
| `@@performance_schema` | `0` | the 1 GB is not observability overhead |
| `@@thread_stack` / `@@net_buffer_length` (+read 128 KB, sort 256 KB, join 256 KB, binlog 32 KB) | 1 MB / 16 KB | ≈1 MB reserved, ≤1.7 MB per connection ⇒ **35 conns ≈ 35–60 MB** |
| backend `GET /api/health` | `process.rss_mb` **207.9**, alert at 512, all caches **0 rows** | idle baseline; no cache growth in this sample |
| `Uptime` / `Connections` | 181 972 s (~2.1 d) / 645 | every restart re-creates the 35 |

Why it looks like "sessions" and isn't:

- **There is no per-user server-side object.** No `flask.session` access, no `secret_key`, no session
  store; `PERMANENT_SESSION_LIFETIME = 300` (`backend/src/app.py:120-122`) is **inert**. The backend is
  pure per-request JWT verification (`backend/src/auth/cognito_utils.py:303` → 401 expired, `:257` →
  503 fail-closed; `jwt_verifier.py:309-312, 361-379`), with **no server-side "last activity"**. A
  logged-in user costs the process **zero bytes**; `signOut()` never reaches it.
- **The 35 are a fixed pool with an eager fill.** `ScalabilityConfig` builds primary 20 + readonly 10 +
  analytics 5 (`backend/src/scalability_manager.py:38-48, 100-194`), and
  `MySQLConnectionPool.__init__` connects `pool_size` times up front (installed
  `mysql/connector/pooling.py:401-435`). Checkout is a **non-blocking** `queue.Queue.get`, raising
  `PoolError` when empty (`:562-594`), so the count **cannot grow per process** — 70 means "two
  instances", not "more users". No idle timeout, no recycle: `db_pool_recycle` is a SQLAlchemy-only
  kwarg and is explicitly not applied (`scalability_manager.py:48`).
- **The "disable" switch is cosmetic.** `backend/src/app.py:138-146` sets a *local*
  `scalability_manager = None` (handed to the health/scalability blueprints at `:281, :288`), but
  `DatabaseManager._use_scalability` stays `True` (`backend/src/database.py:23`), so the first
  `DatabaseManager()` builds the 35-connection manager
  (`backend/src/services/database_connection.py:161-174`). `/api/health` therefore reports
  `scalability.manager_active=false` **while** 35 are open (`routes/system_health_routes.py:190-216`).
- **Production is single-process.** Railway runs `waitress-serve` (`backend/railway.toml:7`) with the
  default **4 threads** (`waitress/adjustments.py:149`); `gunicorn` is not even installed
  (`backend/requirements.txt`), so `gunicorn.conf.py`'s `workers=8`, `threads=25`,
  `max_requests=10000` are **dead configuration** — and there is no worker-recycling safety net.
- **Conclusion:** what stays open is the **connection pool** (bounded, per process) and the **InnoDB
  buffer pool** (configured, per MySQL instance). Fix in **§B.3**; **not** fixed by A1/A2.

## B. Proposed solutions and approach

Two questions per issue: *what to do*, and *which kind of spec*. **Generic** = platform-wide control,
lives in `Common/`, reused by every module. **Special** = a capability with a domain contract that
belongs to one module and carries that module's requirements.

### B.0 Which spec each issue becomes

| Issue | Spec | Kind | Plane | Size |
| --- | --- | --- | --- | --- |
| A1 (+ A2's "log out everywhere") | `Common/app-session-idle` — **shipped 2026-12-27**, archived (`.kiro/specs/Common/_archive/app-session-idle/`) | **generic** | frontend | 2–4 days, no infra |
| A2 (refresh lifetime, then MFA) | `Common/Cognito/cognito-token-hardening` — **spec started 2026-12-27** (`.kiro/specs/Common/Cognito/cognito-token-hardening/`) | **generic** | `infrastructure/` + identity | plan-first Terraform, then a separate identity project |
| A3 | `ZZP/rittenregistratie-device-intake` (**B2**) + `ZZP/rittenregistratie-device-edge` (**B4b**) — both **shipped 2026-12-12** (PR #378) and **archived 2026-12-27** under `.kiro/specs/ZZP/_archive/` | **special (module)** | Flask + frontend + data + ADR | 1–2 weeks |
| A4 | `Common/flask-mysql-resource-posture` — **spec started 2026-12-10** (`.kiro/specs/Common/flask-mysql-resource-posture/`) | **generic** | backend ops | 1–3 days |

Rule of thumb: if the fix protects *every* surface or module, it is generic; if it introduces a *new
writer contract* for a domain's evidence, it is a module spec. The events calendar (§C.5.2) is a
generic SAM public-pages producer — and only if it is built here.

### B.1 Fix A1 + A2 — idle logout, hard ceiling, shorter refresh, second factor

> **Status: shipped (2026-12-27) → A1 and A5 are live.** The client-side half (A1a/A1b/A1c, A5, A2a) is
> `.kiro/specs/Common/_archive/app-session-idle/` (`status: done`, requirements · design · tasks) — landed
> on `test` as PR #359 (`16b26bf8`), reached production through the combined session-hardening promote
> (code in PR #385, docs/spec in PR #388; `deploy-frontend.yml` run `52114549809`). Locked values,
> unchanged: idle **60 min**, warn **5 min**, hard ceiling **24 h**, check every **15 s**, road route
> **draft-preserved (not exempt)**; production sets no idle env vars and runs the in-code defaults.
> The Cognito knobs below (**A3** refresh lifetime, **A4** MFA/passkeys) stay here until
> `Common/cognito-token-hardening` is written.

| Option | Mechanism | Stops A1 (shared device) | Stops A2 (token theft) | Cost |
| --- | --- | :---: | :---: | --- |
| **A1a** open-tab idle timer | listeners (click/key/`visibilitychange`); 60 min idle → `signOut()` | ✅ while the tab is open | ❌ | small, frontend |
| **A1b** boot staleness check | persist `lastActivityAt`; on load `now − last > threshold` → `signOut({global:false})` **before** rendering | ✅ incl. "reopen after days" | ❌ | small, frontend |
| **A1c** warn-then-logout | banner at N−5 min with "stay signed in" | — (UX) | — | small |
| **A2a** hard ceiling on silent refresh | refuse auto-refresh past X hours | partial | partial (client only) | small |
| **A3** shorten `refresh_token_validity` | Terraform `infrastructure/cognito.tf:212` (12 h / 1 d / 7 d) | — | ✅ bounds a stolen token | infra, plan-first |
| **A4** MFA / passkeys on Pool A | `mfa_configuration` is OFF; passkey helpers exist (`signInWithPasskey`, `isPasskeySupported`, `authService.ts:66,131`) | ✅✅ | ✅ | identity + onboarding |
| **A5** log out everywhere | `signOut({global:true})` as an explicit user action | — | ✅ revokes all sessions | small, frontend |

Non-negotiable details:

- **A1a alone does not answer the complaint** — a closed tab never fires a timer. **A1b is mandatory**;
  A1a + A1b + A1c are one component, not alternatives.
- **A1b's timestamp is tamper-able** (clear `localStorage` → bypass). State it in the spec: a hygiene
  control, **not** a security boundary.
- **Route-aware policy, or A1 breaks A3.** Pick one: (a) keep road capture in the app with
  warn-then-logout **plus draft preservation** (keep the in-progress trip in `sessionStorage`);
  (b) exempt the road route (weakest — a phone is the most likely shared device); (c) move road
  capture to the device path (B.2) and keep 60 min everywhere. **Recommended: (a) now, (c) after B.2.**
- **Idle action = default `signOut()`** (revokes this session's refresh token). `{global:true}` belongs
  to an explicit "log out everywhere" action, never to an idle timer.
- **A3 caveat:** a shorter `refresh_token_validity` applies only to **newly issued** tokens; existing
  30-day tokens keep their lifetime until they rotate/expire. Plan a transition window (or one forced
  global sign-out at cutover).
- **A3 and A4 are the only levers against A2.** A true 60-minute idle is only achievable by making the
  *refresh* token expire at 60 minutes — hostile for a workday, and still client-timed for idleness.
- **A4 is the biggest risk reduction**, because there is no second factor at all today; with it, idle
  logout becomes a secondary control.

### B.2 Fix A3 — a paired-device credential on the Flask plane (special spec)

> **Status: shipped (2026-12-12) and archived (2026-12-27).** B2 (`.kiro/specs/ZZP/_archive/rittenregistratie-device-intake/`)
> and its consumer **B4b** (`.kiro/specs/ZZP/_archive/rittenregistratie-device-edge/`), both `status: done`,
> promoted together to `main` in the combined session-hardening promote (PR #378, merge commit
> `4ff2fec1`) after the production DDL. **The B4b production smoke passed 2026-12-27** (pair → context →
> create → replay `200 duplicate` → revoke → identical `401`; procedure in
> `docs/runbooks/zzp-device-tokens.md` §6); B2's own production pairing smoke ran 2026-12-23 (pair →
> listed in the panel → revoke from the panel → re-pair, row 1 revoked / row 2 active). A3 is closed on
> the server side: the paired phone writes trips through `/api/public/zzp/*` with a device credential
> instead of a session.
>
> **Original note — B2 in execution (2026-12-10):** decisions: self-pairing from the app on the device,
> **one ACTIVE device per vehicle** (pairing = change that vehicle's device, enforced by a unique index),
> 180-day token, 5 per tenant, scopes `["trips:create", "context:read"]`, revoke = columns only.
> (requirements · design · tasks, 12 requirements, 8 phases). Locked: opaque hashed token, **pairing code**
> in the QR (never the token), create-only scope + scoped context read, idempotent `client_uuid`, Flask
> edge reusing `TripService.create_trip`, soft revoke. Open for the owner: six decisions in
> `requirements.md` §16 (token lifetime, read scope, device free-text, export marker, ADR sign-off).

**Reuse the fence, not the anonymity.** The public application form (§C.5.1) already proves the
transport — token-less route, payload cap, fail-closed CORS, idempotency, no session. A trip entry is
*owned* and is tax evidence, so it also needs a credential supplying tenant, vehicle and `created_by`.

**Plane: Flask.** Trips are Flask/MySQL data (`backend/src/services/module_registry.py:23, 285` — no
`backing` key → `flask`), and steering `35` rule 5a forbids persisting a module's data through another
plane's storage. A token-less **Flask** edge writes its own plane's data, so the rule holds. It is a new
exception to ADR 0004's verified-only rule → **its own ADR** (steering `44` covers the SAM edge only).

| Option | Shape | Verdict |
| --- | --- | --- |
| **B1** per-device opaque token | high-entropy random token stored **hashed**, bound to `administration` + `vehicle_id` + `created_by`, scope = create-trip (+ minimal read), `revoked_at`, `last_used_at` | **recommended** |
| **B2** pairing flow | pair once from the authenticated app → mint the device token (QR / short code) → phone stores it; login-free thereafter | **recommended onboarding for B1** |
| **B3** long-lived Cognito client | separate public app client with a long refresh token | **reject** — a full user session (all routes, module/role surface), no narrow scope, needs a user identity for a possibly-shared phone, reintroduces the 30-day persistence A1 removes |
| **B4a** SAM intake → MySQL | new SAM store + delivery/sync pipeline into `zzp_trips` | **rejected** with the SAM decision (§C.4.6) and by rule 5a |
| **B4b** token-less **Flask** edge | new public route writing MySQL through the existing `TripService` | **recommended for v1** — **spec started 2026-12-10**: `.kiro/specs/ZZP/_archive/rittenregistratie-device-edge/` |

**Minimum server surface.**

- `POST /api/public/zzp/trips`; credential in the **`X-Device-Token` header** (never URL, never logged).
  Body: `client_uuid` (idempotency), `vehicle_id`, `date`, `start_km`, `end_km`, addresses, `category`,
  `purpose`, optional `notes`.
- Server: token → `(tenant, vehicle, created_by, scopes)`; refuse when ZZP is inactive for that tenant
  (mirror `@module_required("ZZP")` against `tenant_modules`); validate odometer continuity
  **server-side** against the vehicle's last trip; call `TripService.create_trip(...)`; write a
  `zzp_trip_audit` row with action `device_create`; respond `201 {trip_id, next_start_km}`.
- Optional `GET /api/public/zzp/trips/context` — vehicles + last end km **inside the token's scope**, so
  the phone can pre-fill without any read grant on the tenant's ledger.
- Idempotency: `UNIQUE(administration, client_uuid)` so an offline retry cannot double-post.
- **Scope discipline — create only.** Update / cancel / gap-fill / import / commit / export stay behind
  the authenticated routes. *Billing is not on that list and must never appear:* the trip-billing model
  was removed by `rittenregistratie-tax-log-redesign` (`fc31b179f`), so there is no billing surface to
  escalate into. Blast radius = "extra rows, reviewable", not "silent edits to tax evidence".

| Threat | Control |
| --- | --- |
| Lost/stolen phone | token hashed at rest; admin-UI revoke; `last_used_at`; expiry → re-pair |
| Cross-tenant write | tenant from the token, never the body (mirror SEC-3); one `administration` per token |
| Spam / ledger pollution | edge throttle + per-token limit + payload cap + append-only + `source=device` for review |
| Duplicate submissions (offline replay) | `client_uuid` + unique index |
| Impersonation in the audit trail | `created_by` server-stamped as the device label, never client-supplied |
| Token leak via logs/URL/referrer | header only; never log it; mask it in support/error output |
| Privilege creep | no update/cancel/gap-fill/import/commit/export scopes; vehicle pinned |
| Orphaned device after staff change | explicit revoke + expiry; admin list shows label, pairing date, last use |

**Controls that do NOT transfer from the SAM fence** (Flask has no API Gateway):

- **Throttling is per process.** `shared_limiter` uses `storage_uri="memory://"`
  (`backend/src/shared_limiter.py:24-26`) and production is **one** waitress process, so limits are per
  *instance*, reset on restart, not shared across replicas. Use Redis or an edge proxy rule; never claim
  a global rate limit.
- **Payload cap:** `MAX_CONTENT_LENGTH` is 100 MB app-wide (`backend/src/app.py:125`) — useless as a
  public cap; the route needs its own bound measured *before* JSON parse (steering `44`'s control).
- **CORS:** decide per origin and fail closed, like the SAM public edge.
- **Least privilege:** a single-purpose MySQL user for the device path (`INSERT` on `zzp_trips` +
  `zzp_trip_audit`, minimal `SELECT` for vehicle/last-trip validation), not the app's full grant.

**Governance for this spec:** amend or supersede R11.7/R11.9; a new ADR for the token-less Flask edge; a
`zzp_device_tokens` migration + admin revoke UI (all planes, steering `40`); CI/CD tasks per `43`.

### B.3 Fix A4 — connection & memory posture (generic backend spec)

Scope: make the measured memory small and honest. No identity, frontend, SAM or data work.

| # | Control | Change | Effect |
| --- | --- | --- | --- |
| **D1** | Right-size the pool | env-driven pool size (default **5**) with **one** pool, *or* genuinely disable the manager via `DatabaseManager._use_scalability = False` **before** the first instantiation (legacy 10-pool). One pool, not three. | 35 → 5–10 conns/instance; deploy peak 71 → ≤20 |
| **D2** | Make the disable real, or delete it | `app.py:138-146`'s local `None` is cosmetic (§A4). Enforce it at `DatabaseManager`, or drop the block — stop logging one thing while doing another | removes a standing false signal |
| **D3** | Tell the truth in `/api/health` | report `_legacy_pool` / `_scalability_manager`, configured pool size, `Threads_connected`, idle count (`SHOW STATUS` / `PROCESSLIST`, cached ~30 s) | the operator can see the pool; today it says `manager_active=false` |
| **D4** | Alert on instances, not users | alarm when conns > `pool_size × live instances × 1.2` sustained; keep the existing RSS alert (`MEMORY_ALERT_THRESHOLD_MB`, default 512) | 70 = "two instances", not "more users"; a real leak shows as RSS |
| **D5** | Decide the InnoDB buffer pool | keep 1 GB, or set it to a share of the MySQL plan and watch `Innodb_buffer_pool_reads / read_requests` | this *is* the 1 GB of MySQL RSS |
| **D6** | Fix the process-lifecycle story | accept waitress (no recycling) or move to gunicorn with `--threads` / `max_requests`; then **delete or correct `gunicorn.conf.py`** | removes the "8×25 = 200 concurrent" fiction |
| **D7** | Background cache sweep (minor) | `_evict_inactive()` only runs inside `get_data()` (`backend/src/mutaties_cache.py:126`); hook it to the same maintenance timer as D2 | irrelevant at 1–3 tenants, correct beyond |
| **D8** | Raise `wait_timeout`? | **no change** — 28 800 s already; the client pool is the part that never closes | avoids a pointless config change |

**Sizing rule (the one number to document, per steering `36`):** the pool must be ≥ the request
concurrency the process can reach, and no larger. `waitress --threads=4` ⇒ pool 5 is enough; raising
threads without raising the pool produces `PoolError("...pool exhausted")` immediately, because checkout
is non-blocking. Three pools for a 4-thread server is the root of the 35.

**Verification (read-only; repeat after each change).**

```bash
PATH=backend/.venv/bin:$PATH backend/scripts/railway-db.sh -q \
  "SELECT command, COUNT(*) n, MIN(time) oldest_s FROM information_schema.processlist GROUP BY command"
PATH=backend/.venv/bin:$PATH backend/scripts/railway-db.sh -q \
  "SHOW GLOBAL STATUS WHERE Variable_name IN ('Threads_connected','Max_used_connections','Connections')"
curl -s https://<backend-host>/api/health | python -m json.tool
```

Pass criteria: idle conns == configured pool size; a deploy leaves nothing behind from the old instance;
`Max_used_connections` never exceeds pool size × instances; `process.rss_mb` < 512 with caches loaded;
after D3 the health fields match the processlist.

**What this will NOT buy** (so the win is not claimed twice): 35 → 5 removes ≈**30 idle connections
(40–50 MB)** on the MySQL side and a few MB in the backend. It does **not** touch the 1 GB buffer pool
(D5) and does **not** reduce the 207.9 MB idle RSS. **What does not reduce this at all:** idle logout
(A1), `signOut({global:true})` (A5), shorter refresh lifetime (A3), MFA (A4) — those change Cognito and
browser storage; the backend holds no per-user state.

### B.4 Sequenced plan

| Step | Work | Issue | Why here |
| --- | --- | --- | --- |
| 0 | **D1+D3** — right-size the pool, report it honestly, verify with `processlist` | A4 | measurable today; no infra/identity/frontend; the symptom people actually report |
| 1 | **A1a+A1b+A1c** — idle component; persist `lastActivityAt`; stale on boot → `signOut({global:false})` before render; warn at N−5; keep a trip draft | A1 | no infra; fixes the literal complaint; tests under `frontend/src/__tests__` (steering `33`) |
| 2 | Decide the **idle threshold per route** (default 60; road route = draft-preserved until step 6) | A1/A3 | so A1 does not break A3 |
| 3 | **A5** — `signOut({global:true})` as "log out everywhere" + documented sign-out semantics | A2 | small, high value on a lost device |
| 4 | **A3** — shorten `refresh_token_validity` (12 h / 1 d / 7 d), plan-first Terraform TEST→PROD | A2 | the only control that binds token theft |
| 5 | **A4** — MFA / passkeys for Pool A (currently OFF) | A2 | biggest risk reduction; own spec |
| 6 | **B** — device credential + token-less Flask intake + `zzp_device_tokens` + pairing + admin revoke | A3 | own ZZP spec + ADR; amend R11.7/R11.9 |
| 7 | **Events calendar** as an `event_calendar` producer (or reconcile the external app's slug) | — | only when the calendar is picked up |

Every graduating spec carries its CI/CD task set (quality gates, branch→env deploy, promote
`test`→`main`) per steering `43`; none of these ship by hand-typed deploy.

**Release strategy (owner, 2026-12-10): ONE combined `test → main` for all of session-hardening.**
Nothing from this programme reaches production piecemeal: A1/A2-client (idle session, already on `test`),
B2 (device pairing) and any other graduated item accumulate on `test` until the programme is complete,
then a single promote PR ships them together. Rationale: one deploy window, one production migration
step, one smoke test, one rollback decision — fewer half-applied states across identity, frontend and
data.

Consequences: (a) a spec can be `Complete` on `test` but **not archived** until the combined promote
ships; (b) the DB migrations of all included specs run together, in the order their specs list, inside
that window; (c) the Full Test Suite on `test` is the gate for the single promote, not a per-spec run.

**State (2026-12-11): the gate is met.** Everything in scope is on `test` — Full Test Suite run
**48862588511** at `2a342d55` (the #370 merge): Frontend, SAM, Backend Full and Backend Lint all green
(the previous green, run 48672290173 at `0a204b2b`, covered the pre-#370 tree). Outstanding before the
single promote PR can be opened: nothing blocking on the engineering side — the promote itself is
**owner-run** (steering `43`), B2's production migration runs **inside** that window (B2 task 6.2), and
B3's post-promote probe + the runbook's "after" numbers follow it (B3 6.4 / 5.2). **B4b (the paired-phone
page) does not gate this promote** — it is spec-only, so the pairing UI ships without its consumer until
that spec is built, which is exactly the state the owner was asked to decide on (options a/b/c).

## C. Background and evidence

### C.1 The five access surfaces — where a session exists and where it does not

| # | Surface | Entry point | Session? | What authorizes it |
| --- | --- | --- | --- | --- |
| **S1** | Admin/staff app (Flask + authenticated SAM routes) | `frontend/src/App.tsx:634-642` (`AuthProvider`→`TenantProvider`→`AppContent`) | **Yes** — Amplify | Cognito Pool A JWT; `X-Tenant` is a *selector* validated against `custom:tenants` (steering `22`); per-tenant roles from MySQL |
| **S2** | ZZP quick entry `/zzp/ritten/quick` | `appPages.tsx:98` → `App.tsx:469-476` (inside `AppContent`) | **Yes** — same as S1 | Bearer id token + `X-Tenant`; Flask `@cognito_required(["zzp_crud"]) + @tenant_required() + @module_required("ZZP")` |
| **S3** | Public events calendar | not in this repo (h-dcn); named as the future `event_calendar` page kind (`slug_marker_store.py:117-122`) | **No** | the link/slug only — public READ |
| **S4** | Public application form `/apply` | `App.tsx:584-610` renders `PublicApplicationFormRoute` **outside** `AuthProvider` | **No** | token-less SAM public API (`MembersPublicApi`, no `DefaultAuthorizer`, `sam/members/template.yaml:1522+`) → `public_app.handler`, which never calls `_authenticate_and_authorize`; slug→tenant from the `_slugs/{slug}` marker |
| **S5** | Authenticated Members/SAM module routes | module APIs | **Yes** | verified JWT only (ADR 0004/0007) |

S3/S4 are the platform's **sanctioned no-login model**: they never have a session, so an idle logout
cannot affect them and they cannot be "session-hardened". **A1/A2 are S1 concerns**; **S2 is the only
surface where A1 and A3 actually collide.**

### C.2 The session as built

1. **Configured once at boot.** `frontend/src/index.tsx:11` → `Amplify.configure(awsconfig)`; config in
   `frontend/src/aws-exports.ts` (authorization-code + PKCE, scopes `openid/email/profile`, pool/client
   selected by `APP_ENV`, **no client secret**).
2. **Storage is the default `localStorage`.** No storage override is configured, and the installed
   `@aws-amplify/core` default is `getLocalStorageWithFallback()`
   (`node_modules/@aws-amplify/core/dist/esm/storage/DefaultStorage.mjs`). Tokens survive tab close and
   browser restart; Amplify rehydrates on load.
3. **The backend is stateless.** Pure per-request JWT verification (`@cognito_required` →
   `extract_user_credentials` → `JWTVerifier.verify_token`, RS256 vs JWKS, `iss`/`aud`/`exp` + 30 s
   leeway). Expired → 401 (`backend/src/auth/cognito_utils.py:303`); unconfigured verifier in prod → 503
   fail-closed (`:257`; `jwt_verifier.py:309-312, 361-379`). `PERMANENT_SESSION_LIFETIME = 300`
   (`app.py:120-122`) is **inert** — no `secret_key`, no `flask.session`. There is **no server-side "last
   activity"**: a client holding a refreshed token is indistinguishable from an active user, so idle
   logout **cannot** be enforced server-side without proxying token refresh (out of proportion) or
   shortening the refresh lifetime.
4. **Token lifetimes and `signOut` semantics** — see A2 (`cognito.tf:212-214, 184, 122`; Amplify
   `signOut.mjs` + `types/inputs.d.ts:29-34`).

### C.3 What v1 got wrong (corrections that shaped A/B)

| v1 claim | Verified finding |
| --- | --- |
| Amplify + 30-day refresh + `localStorage` keep users in for days | ✅ correct, still the crux |
| 60-minute token validity ≠ 60-minute idle logout | ✅ correct |
| Backend is stateless; idle must be client-driven | ✅ correct — and it is why A1 must include a **boot** check |
| "Listeners + timer" delivers 60-minute idle | ❌ incomplete: a **closed tab never fires a timer** ⇒ A1b is mandatory |
| (implicit) idle logout protects against token theft | ❌ only a shorter refresh lifetime / revocation / MFA does (A2, A3, A4, A5) |
| (implicit) public surfaces must be reconciled with idle logout | ❌ S3/S4 have no session — disjoint by construction (C.1) |
| "No-login phone logger" is a new, optional auth surface | ⚠️ it is new **and** it contradicts shipped R11.9, and its plane (Flask) makes it an architecture decision, not an endpoint tweak |
| (not mentioned) MFA, device tracking, `signOut` semantics, memory | ✅ added in v2/v2.3: MFA **OFF**, no `device_configuration`, default `signOut()` revokes the session's refresh token, and the memory complaint is the pool + InnoDB, not sessions (A4) |

### C.4 ZZP trips on Flask vs SAM — the analysis behind the rejection

> Requested 2026-12-10, **rejected** in §C.4.6. Kept as the record of *why*, and as the cost baseline
> should whole-module C ever be considered. **Engineering judgements, not measurements** (±40%, one
> senior dev using Members as the worked template; excludes Go/No-Go gate, live soak, UX review).

#### C.4.1 What was in scope (measured)

| Surface | Size (verified in the tree) |
| --- | --- |
| Backend routes | 21 endpoints — 17 in `zzp_trip_routes.py:48-457` (vehicles 4, trips 9, presets 4) + 4 import/export (`zzp_trip_import_export_routes.py:52,142,179,214`); 691 LOC |
| Backend services | 2,787 LOC (trip 325, query 299, calculation 293, import 683, export 598, vehicle 279, preset 310) |
| Tables | 4 MySQL tables, 3 FKs: `zzp_vehicles` (unique plate per administration), `zzp_trips` (generated `distance_km`, `version`, soft-cancel), `zzp_trip_audit` (FK → trips, JSON `changed_fields`), `zzp_route_presets` |
| Frontend | 2,449 LOC: `ZZPTrips`, `ZZPTripQuick`, `ZZPTripImport`, `TripModal`, `tripService`, `zzpTrip` types |
| Parameters | 7 `zzp_ritten.*` keys via the MySQL `ParameterService` (`zzp_trip_service.py:148-155`) |
| **Out of scope (stays Flask)** | invoices, time entries, debtors/creditors, invoice PDF/mail, storage, contacts |

**Two things make it smaller than a typical migration.** (1) Trips are now a **self-contained
aggregate** — the tax-log redesign removed the contact FK and the billing/invoice FK, so a trip read or
write needs no cross-domain join. (2) The **SAM edge already exists** (`sam/shared/auth_utils.py`,
repository/`tenant_id` pattern, handler guard, per-module stack + OIDC deploy, `MEMBERS` as a 22-route
worked example).

**Two things make it bigger.** (1) **Export/import are not CRUD** — WeasyPrint for PDF
(`zzp_trip_export_service.py:392-413`), pandas/openpyxl for CSV/XLSX (`:21-23`), multipart upload for
import; in Lambda that means a container image (pango/cairo), binary responses, and the API Gateway
10 MB / 6 MB ceilings versus today's 100 MB `MAX_CONTENT_LENGTH`. (2) **Parameters live in MySQL** — a
Lambda may not read MySQL on the request path (`module-contract.md`, Seam 3), so `zzp_ritten.*` must
move to a module-owned store (steering `35` rule 5a) or an S3 projection, with a parity test for all 7.

#### C.4.2 What "separate module" would have meant mechanically

A trip-only SAM module cannot be a `backing` tweak on the existing `ZZP` entry (ZZP still owns
invoices/time entries on Flask, and a module has exactly one backing kind). It needs its **own registry
key** (`ZZP_TRIPS`) with `backing.kind="sam"`, an `api_base_env`, `data_namespace="zzp_trips"`, its own
`tenant_modules` entitlement, roles (`ZZP_TRIPS_*` or reuse `ZZP_*` — a decision), nav gating
(`App.tsx:105`), its own `samconfig.toml` + TEST/PROD stacks + deploy workflow, and inclusion in the
SAM guard scan. Single-table sketch: `tenant_id` PK with `VEH#`, `TRIP#<vehicle>#<date>#<id>`,
`AUDIT#<trip>#<version>` (trip + audit in one `TransactWriteItems`), `PRESET#`, `META#counter`. Open
modelling questions: year summary as a fold vs maintained counters; gap detection needs
last-trip-per-vehicle (GSI, not scan); preset ranking needs a GSI or a maintained top-N list.

#### C.4.3 Effort (dev-days, one senior dev)

| Workstream | Days | Note |
| --- | --- | --- |
| Design spec + ADR + module key/registry/entitlement/roles/nav | 3–5 | incl. `ZZP_TRIPS` vs reuse-`ZZP` |
| DynamoDB model + repository + tenant/conditional/transaction tests | 8–12 | five access patterns; ID counter; backfill-safe |
| Domain/service port (trip, vehicle, preset, calculation, import validation) | 8–12 | reuse rules; drop SQL + `ParameterService` |
| Handler edge (21 routes, auth/entitlement, error envelope, binary responses) | 3–5 | thin adapter over the domain |
| Import/export parity (WeasyPrint/pandas packaging, S3 presigned flow) | 5–8 | **highest unknown** |
| Data migration (dry-run, checksums, ID/audit preservation, reconciliation) | 4–6 | four tables; audit ordering |
| Frontend service/base-URL + module gating + tests | 3–5 | most of the 2,449 LOC unchanged |
| CI/CD (workflow, `samconfig.toml`, TEST/PROD stacks, alarms, guards) | 2–4 | own task per steering `43` |
| Parallel run + cutover rehearsal + rollback drill | 4–6 | freeze window, dual-read diff, restore test |
| **Total** | **40–63 dev-days ≈ 8–12 dev-weeks solo** | ≈5–6 calendar weeks with two; +20–30% if container Lambda |

#### C.4.4 Risks (ranked; the ones that would have decided the project)

| # | Risk | Likelihood / impact | Why it bites | Mitigation |
| --- | --- | --- | --- | --- |
| R1 | Tax-evidence corruption at cutover | Med / **Critical** | Belastingdienst evidence: dual-write drift, missed rows, collisioned IDs, lost audit versions | shadow read-only first; row counts + hash reconciliation; freeze window; dual-read diff; MySQL as read-only archive |
| R2 | Two systems of record in one module | High / High | trips in DynamoDB, invoices/time entries in MySQL; no joins; backups/DR/retention diverge | acceptable only while trips stay self-contained; document the boundary; forbid new cross-plane FKs |
| R3 | Export parity / latency | High / High | WeasyPrint system libs, 10 MB/6 MB ceilings, cold starts | container Lambda or S3-presigned exports; golden-file tests (PDF text + XLSX cells); p95 budget |
| R4 | 7-year retention vs DynamoDB PITR | Med / High | PITR is 35 days, not retention | scheduled S3 export (versioned, object-lock) + restore drill |
| R5 | DynamoDB modelling mismatch | Med / Med | summary/ranking/gap are SQL-shaped; scans and counter contention are easy to introduce | prove all five access patterns; GSI queries; keep the "no `.scan()`" guard |
| R6 | Numeric-ID API contract | Med / Med | routes use `<int:trip_id>`/`<int:vehicle_id>`; DynamoDB has no auto-increment | per-tenant counter seeded from `MAX(id)`, or opaque IDs |
| R7 | Parameters (`zzp_ritten.*`) | High / Med | a Lambda cannot read MySQL per request | module-owned config item + admin editor, or S3 projection; parity test |
| R8–R12 | Entitlement/nav regression · mobile latency · operational split (extra stack/runbooks/alarms) · CI guard drift · exit cost | Med / Med | the unglamorous half of running a second plane | enable in TEST first, fail closed, reuse Members' runbooks, add the module to guard scope before first deploy, keep an export path back |

R2 and R3 were the two that needed a *decision* rather than a mitigation — and with option B rejected,
neither needs deciding now (they are prerequisites only if whole-module **C** is ever taken up).

#### C.4.5 Operating cost

Assumptions: 1–3 tenants, ~15k trips/year, 1 KB/item, ~50k Lambda invocations and ~20 exports/month,
eu-west-1 list prices, existing stacks/egress excluded. Marginal AWS ≈ **$0.30–1 / month** (<$0.05
DynamoDB, ~$0.07 Lambda, ~$0.18 API Gateway, ~$0.05 logs, ~$0.02 S3); at 100× volume ≈ **$30–50 /
month**. Two conclusions: **cloud spend is not the decision driver**, and **there are no infra savings
that offset the build** — MySQL/Railway stays for invoices, time entries, debtors and the rest of Flask,
so you pay for both planes. The real cost is people: 8–12 dev-weeks (illustratively €30k–45k loaded, not
a quote), +2–4 h/month deploys/alarms, +1–2 h/quarter backup drills, plus on-call surface and two idioms
for one module's data.

#### C.4.6 Decision — rejected, closed

**Owner decision (2026-12-10): option B is rejected — "no valid reason to migrate ZZP trips to SAM".**
**Closed, not deferred.** Consequences:

- The **device edge (B.2)** is the only ZZP work from this item, and it is a Flask route writing Flask
  data: no SAM intake, no sync pipeline, no `ZZP_TRIPS` module key.
- **Whole-module C** (trips + invoices + time entries + debtors/creditors + PDFs/mail, 20–30 dev-weeks)
  is the only SAM route, and only under its own programme (retire Railway/MySQL, or make SAM the default
  for all modules). It is **not** a follow-up to this item.
- Option matrix, for the record: **A** keep Flask + device edge (1–2 weeks, recommended) · **B**
  trip-only SAM module (8–12 weeks, **rejected**) · **C** whole ZZP (20–30 weeks, separate programme) ·
  **D** SAM intake syncing into MySQL (**rejected** — rule 5a + CQRS complexity).

### C.5 The sanctioned no-login precedents (what to copy, what not to)

#### C.5.1 The Members application form — a token-less write that already works

`/apply` is rendered **outside** `AuthProvider` (`frontend/src/App.tsx:584-610`), and
`submitApplication` sends **no** `Authorization` header (`frontend/src/services/applicationApi.ts:75-85,
359-386`). Server side: `MembersPublicApi` has **no `DefaultAuthorizer`**
(`sam/members/template.yaml:1522+`; usage plan `:1543+`; `MembersPublicFunction` `:1596`) and routes to
`sam/members/handler/public_app.py`, which **never** calls `_authenticate_and_authorize`; the tenant comes
from the `_slugs/{slug}` marker **body**, never from the request body.

The fence is the point (ADR 0008 + ADR 0010 + steering `44`): honeypot, payload cap, fail-closed CORS
(per tenant embed origins + the slug's own host), API-Gateway stage throttle + usage plan,
least-privilege IAM, readiness gate (`mail_certified` + `mail_domain`), and a **non-probeable 404** for
unknown *and* unpublished slugs. Record authoritative, email best-effort. **B.2 copies this fence and
adds a device credential** — the applicant is anonymous and owns nothing; the trip writer owns tax
evidence.

#### C.5.2 The events calendar — public read, a different decision

- **No session**, so A1/A2 do not touch it and it cannot be "hardened". It is a public **read** producer.
- **"Everyone with the link" is a capability-URL decision, not a hole.** Record whether the slug is
  *unguessable* (share-only; the URL is the secret) or *discoverable* (public tenant page, indexable) —
  that drives slug generation, `Cache-Control`/SEO, and any future "regenerate link" action.
- **If built here:** `kind = event_calendar` on the SAM public-pages platform (ADR 0010 §4;
  `KNOWN_KINDS` at `sam/members/repository/slug_marker_store.py:117-122`) — publish `{slug}/index.html`
  with the shared rendering library and claim `_slugs/{slug}`; never a parallel slug store, bucket or
  CloudFront path (ADR 0010 D7). If it stays an external h-dcn app, it must still claim its slug in the
  shared namespace or the two will collide later.
- **Posture:** read-only, tenant-published content only (no member PII), CSP `frame-ancestors` default
  closed, no write path. **An RSVP later is a NEW public write edge** — steering `44` (closing note)
  requires the intake pattern *plus its own ADR companion*; it does not inherit the calendar's pass.

### C.6 Open questions (each needs a decision before a spec)

1. **Idle policy:** hard logout at 60 min, or warn at N−5 then logout? "Remember me" exception?
2. **Idle action:** default `signOut()` (recommended), and where "log out everywhere" lives in the UI.
3. **Per-route policy:** draft-preserved road route now (recommended), exempt it, or move it in step 6?
4. **A3 value:** 12 h / 1 d / 7 d for admin/staff — and one forced global sign-out at cutover?
5. **A4:** enable MFA/passkeys for Pool A now (currently OFF), making idle logout secondary?
6. **ZZP "without login":** anonymous capture or paired device? (Recommend paired device, B.1/B.2.)
7. **Device-token scope:** create-only, or a minimal read too? Are free-text `client_name`/notes allowed
   from the device, or app-only? (Billing is not a question — that model was removed.)
8. **Corrections/provenance:** device trips corrected only in the authenticated app? Does the export/PDF
   need a visible `source=device` marker for Belastingdienst review?
9. **Calendar:** unguessable capability slug or discoverable public page? Member-only content? RSVP?
10. **Sign-off:** who owns the ADR for the token-less Flask edge, and the R11.7/R11.9 amendment?
11. **Pool size (D1):** 5 with waitress' 4 threads, or `DB_POOL_SIZE` so threads and pool move together?
12. **MySQL memory (D5):** accept the 1 GB `innodb_buffer_pool_size`, or reduce it and watch the hit ratio?
13. **Process lifecycle (D6):** keep single-process waitress, or gunicorn with `max_requests`? And does
    `gunicorn.conf.py` get fixed or deleted?

### C.7 Evidence index (all read 2026-12-10)

**Session / identity**
- `frontend/src/index.tsx:11` (`Amplify.configure`) · `frontend/src/aws-exports.ts` (PKCE, no secret, no
  storage override) · `node_modules/@aws-amplify/core/.../DefaultStorage.mjs` (localStorage default).
- `infrastructure/cognito.tf:212-214` (30 d / 60 m / 60 m), `:184` (public client), `:122` (MFA OFF); no
  `device_configuration` block.
- `node_modules/@aws-amplify/auth/.../apis/signOut.mjs` + `.../types/inputs.d.ts:29-34` (clientSignOut vs
  global).
- `frontend/src/services/authService.ts:173-175, 396-410, 66, 131`;
  `frontend/src/context/AuthContext.tsx:147-155`; `frontend/src/App.tsx:126-128, 634-642`;
  `frontend/src/appPages.tsx:98`.
- `backend/src/auth/cognito_utils.py:303` (401), `:257` (503 fail-closed);
  `backend/src/auth/jwt_verifier.py:309-312, 361-379`; `backend/src/app.py:120-122` (inert session
  lifetime), `:125` (100 MB `MAX_CONTENT_LENGTH`).

**ZZP trip path**
- `backend/src/routes/zzp_trip_routes.py:49-51, 66-68, 84-86, 104-106, 126-128, 167-169` (triple
  decorators) · `zzp_trip_import_export_routes.py:52,142,179,214`.
- `backend/src/services/zzp_trip_service.py:84-106` (create/update/cancel/gap-fill), `:148-155`
  (`ParameterService`), `:160, :316` (tables) · `module_registry.py:23, 285` (no `backing` → flask).
- `frontend/src/services/tripService.ts:6-13` → `apiService.ts:74-85` (Bearer + `X-Tenant`).
- `.kiro/specs/ZZP/rittenregistratie/requirements.md:236` (R11 AC 9 persistent mobile session),
  `:228-235` (quick entry, PWA, 44 px targets).
- `backend/src/routes/signup_routes.py:43, 91, 122` (existing token-less Flask routes);
  `backend/src/shared_limiter.py:24-26` (`memory://`).

**Memory / connections (measured on production)**
- `backend/scripts/railway-db.sh` — read-only probe path used for every DB number in A4.
- `information_schema.processlist` — 35 backend sessions, all `Sleep`, `Time` 867–875 s then 1157–1158 s
  (same pool, lockstep); + 3 probe rows + 1 `event_scheduler`.
- `SHOW GLOBAL STATUS` — `Max_used_connections=71`, `Threads_connected=37`, `Threads_created=496`,
  `Connections=645`, `Uptime=181972`, `Aborted_connects=2`.
- Server variables — `max_connections=151`, `wait_timeout=28800`, `interactive_timeout=28800`,
  `performance_schema=0`, `version=9.7.4`, `innodb_buffer_pool_size=1073741824` (+ 4 instances),
  `thread_stack=1048576`, `net_buffer_length=16384`, `read_buffer_size=131072`,
  `sort_buffer_size=262144`, `join_buffer_size=262144`, `binlog_cache_size=32768`.
- `GET /api/health` — `process.rss_mb=207.9`, alert 512, all caches 0 rows,
  `scalability.manager_active=false` (**wrong**), `concurrent_user_capacity="1x baseline"`.
- `backend/src/scalability_manager.py:38-48` (`db_pool_size=20`, `db_pool_recycle` not applied),
  `:100-194` (20/10/5 pools), `:196-250` (checkout closes back to the pool).
- `backend/src/services/database_connection.py:161-174, 180-235, 255-364` (manager vs legacy 10-pool,
  `conn.close()` in `finally`) · `backend/src/database.py:22-57` (`_use_scalability = True`).
- `backend/src/app.py:138-146` (cosmetic `None`), `:279-288` (passed to health/scalability blueprints) ·
  `backend/src/routes/system_health_routes.py:190-216, 278-296`.
- `backend/src/mutaties_cache.py:40-55, 113-158, 190-210, 228-270` (per-tenant TTL cache, eviction only
  via `get_data`, `memory_usage(deep=True)` stats).
- `backend/.venv/.../mysql/connector/pooling.py:401-435` (eager fill), `:562-594` (non-blocking checkout,
  `PoolError`) · `backend/railway.toml:7` (`waitress-serve`) · `waitress/adjustments.py:149`
  (`threads = 4`) · `backend/requirements.txt` (`waitress==3.0.0`, no gunicorn).
- `.kiro/specs/Common/concurrency-and-memory/{requirements,design,tasks}.md` — earlier memory work
  (bounded `QueryCache`, per-tenant caches, RSS alert); it explicitly out-of-scoped reducing
  ScalabilityManager connections, which D1 revisits.

**Public pages / intake**
- `sam/members/template.yaml:1522+,1543+,1596` (`MembersPublicApi`, usage plan, function) ·
  `sam/members/handler/public_app.py` · `sam/members/repository/slug_marker_store.py:117-122`.
- `frontend/src/App.tsx:584-610` (`/apply` outside `AuthProvider`) ·
  `frontend/src/services/applicationApi.ts:75-85, 359-386`.
- `docs/decisions/0008-public-unauthenticated-intake-sam-edge.md`,
  `docs/decisions/0010-sam-public-pages-platform.md`, `.kiro/steering/44-sam-public-intake.md`,
  steering `35` (rules 5, 5a, 6), `39`, `43`.
- `.kiro/specs/Members/_archive/14 - public-pages-multi-tenant-serving/requirements.md` R3.5, R5, R10 ·
  `Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md` (Seams 1–4) ·
  `Members/_archive/01 …/s5-members-first-migration/{migration-plan.md,go-no-go.md}`.

### C.8 Change log

| Date | Change |
| --- | --- |
| 2026-10-22 | v1 created (surfaced by the Railway-breach rotation; out of scope for it) — A1–A3, B1–B3, four open questions. |
| 2026-12-10 | v2: split the concern into idle-logout (A) vs bearer-token (B) vs login-free capture (C); re-verified every claim; placed the three named surfaces (ZZP quick entry, events calendar, application form); re-scoped idle logout to S1 with a mandatory boot-staleness check; reframed the trip writer as a device credential. |
| 2026-12-10 | v2.1: removed "billing" from the trip scope enumeration (the model was deleted by `rittenregistratie-tax-log-redesign`). |
| 2026-12-10 | v2.2: added the SAM trip-migration impact analysis (scope, effort, risks, cost, options). |
| 2026-12-10 | v2.3: ZZP→SAM **rejected**; added the measured memory finding (35 pooled connections + 1 GB InnoDB buffer pool, not sessions) and its controls; corrected the "gunicorn workers" claim to the real waitress/4-thread production. |
| 2026-12-10 | v3: **structure rewrite for readability** — A = issues, B = solutions + which spec (generic vs module), C = background/evidence; 856 → **569** lines; no new analysis. Absorbed and deleted `optional-followups-scalability-logging.md` (pool/recycle → A4 + B.3; logging-to-stdout already implemented in `backend/src/logging_setup.py`; "users consume memory" → refuted in A4). |
| 2026-12-10 | v3.1: **B.1 graduated** — the client-side half (A1a/A1b/A1c, A5, A2a) became the spec `.kiro/specs/Common/_archive/app-session-idle/` (requirements R1–R9, design, tasks; ~3–4 dev-days, frontend only). A3/A4 (refresh lifetime, MFA) remain here for `Common/cognito-token-hardening`. |
| 2026-12-27 | v3.2: **B.1 shipped and closed** — `Common/app-session-idle` is live in production (code PR #385, docs/spec PR #388, merge `91e98482`), spec marked `Complete` and archived with `.config.kiro` `status: done`. A1/A5 read "shipped → this spec"; **B2 + B4b** (the paired-device credential, §B.2) likewise shipped and closed the same day after its production smoke. Still open here: A2 (refresh lifetime → `Common/cognito-token-hardening`) and A4 (§B.3). |
| 2026-12-27 | v3.3: **A2/A4 graduated** — the spec `Common/Cognito/cognito-token-hardening/` (Draft) scaffolded in the Cognito sub-area, seeded from A2 (refresh lifetime) + A4 (MFA/passkeys on Pool A), with **Phase 0 = the MFA-vs-passkey decision** (ADR 0012) because the repo already chose passkeys and turned MFA OFF (PassKey Decision 1.1). Name preserved so the existing cross-references (`app-session-idle`, `rittenregistratie-device-edge`) stay valid. |
| 2026-12-27 | v3.4: **A4 reframed as scope drift — "MFA" collapses.** Review found the platform grew **two first factors** (passkey + password; `Login.tsx:406-454`) while `mfa_configuration = "OFF"` was a deliberate choice to keep passkeys working. Since a passkey is itself multi-factor, the posture is **choice-based auth**, not MFA: **passkey preferred · password transitional · email-OTP recovery · MFA OFF · Essentials now, Plus later for threat protection**; plus **borrowed-device (cross-device/QR) sign-in** and **shared-device session hardening** (`sessionStorage` + `Clear-Site-Data`). The A4 "biggest risk reduction" note is superseded: the reduction comes from passkeys + a shorter refresh lifetime, not a TOTP toggle. Spec (`Common/Cognito/cognito-token-hardening/`, Draft) rewritten accordingly; ADR 0012 to record it. |
| 2026-12-27 | v3.5: **D0.5 resolved + provisioning constraint.** Password retirement trigger set: convert via **email + code → immediately offer passkey creation** (`registerPasskey()`); retire the password once adoption completes. Email+code is the bootstrap then recovery. |
| 2026-12-27 | v3.6: **Email+code mechanism decided (provisional).** **native Cognito `EMAIL_OTP` for bootstrap**; the custom SES flow kept for **admin resets**. |
| 2026-12-27 | v3.7: **Remaining §0 decisions locked.** D0.2 refresh lifetime = **1 day**; D0.3 transition = **natural expiry** (no forced global sign-out); D0.4 = **keep Essentials** (Plus later only for threat protection). |
| 2026-12-27 | v3.8: **Account creation/scoping moved OUT of scope.** The "scoped self-service" wording was judged too abstract for a token-hardening spec; account creation & access scoping are owned by the **tenant onboarding/provisioning flow** (`Common/onboarding/create_new_tenant`, `onboarding-initial-admin-user`; per-tenant apps in `tenant_modules`, managed by `sysadmin_tenants.py:497/573`). Spec R7 now **assumes the account exists** and keeps only bootstrap/recovery; design D0.6 is an out-of-scope marker. The "list of approved apps" is `MODULE_REGISTRY` (code) + `tenant_modules` (per-tenant, SysAdmin editor). |
| 2026-12-27 | v3.9: **ADR 0012 written.** `docs/decisions/0012-pool-a-choice-based-auth-passkey-preferred.md` (Accepted) records D0.1–D0.7: Pool A is choice-based (passkey preferred · password transitional), **MFA stays OFF**, **native `EMAIL_OTP`** bootstrap→offer-passkey (custom SES for admin resets), borrowed-device cross-device (QR), shared-device session (`sessionStorage` + `Clear-Site-Data`), refresh **1 day** (natural expiry), keep **Essentials**. PassKey Decision 1.1 marked superseded-in-part; `PassKey/passkey-implementation.md` header now cross-links it. |
| 2026-12-27 | v3.10: **Implementation started.** `infrastructure/cognito.tf` refresh token shortened **30 d → 1 d** (D0.2; unit `days`; plan-first TEST→PROD, apply is owner-run — tasks 1.2–1.5). Spec `Common/Cognito/cognito-token-hardening/` flipped **Draft → In Progress** (Phase 0 ✅). Steering `21-identity.md` updated (Pool A = Essentials; choice-based factor policy). |
| 2026-12-27 | v3.11: **Phase 1 applied to production.** `aws_cognito_user_pool_client.myadmin_client` now has `refresh_token_validity = 1` (unit `days`); plan was **0 add / 1 change / 0 destroy**, applied via the reviewed saved plan; re-`plan` → **"No changes"**. `describe-user-pool-client` confirms `RefreshTokenValidity=1` (access/id 60 min); `get-user-pool-mfa-config` still `OFF`; `ExplicitAuthFlows` unchanged (`ALLOW_USER_AUTH` + `ALLOW_USER_SRP_AUTH`, so passkey + password both intact). Natural expiry (D0.3) — existing tokens keep their lifetime. **NB:** the `infrastructure/` root is **prod-only** (no TEST pool/workspace), so this reached production directly rather than "plan-in-TEST". |
| 2026-12-27 | v3.12: **TEST-pool passkey fix (localhost).** Localhost passkey registration failed (`Passkey registreren mislukt`) because the standing test pool `myAdmin-test` (`eu-west-1_xyrlzfqbl`) had **no `WebAuthnConfiguration`** (RP ID → hosted-UI default → `RelyingPartyMismatch`) and `AllowedFirstAuthFactors=[PASSWORD]`. Fixed: `set-user-pool-mfa-config` → `RelyingPartyId=localhost,UserVerification=preferred`; `update-user-pool --auto-verified-attributes email --policies 'PasswordPolicy=…,SignInPolicy={AllowedFirstAuthFactors=[PASSWORD,WEB_AUTHN]}' --lambda-config <pretokengen-test>` (trigger preserved; before/after diff = only `Policies`+`LastModifiedDate`). Production unchanged. **Follow-up:** TEST-pool config is manual — codify it (not in the prod-only `infrastructure/` root). |
| 2026-12-27 | v3.13: **Localhost passkey confirmed working** (after the v3.12 TEST-pool fix). Deferred follow-up acknowledged: once passkey adoption completes, the **email/password form and its fields on the login page are no longer needed** — the target is a **formless "Sign in with a passkey"** control + recovery link (Google *Passkeys use cases*; a passkey carries the username). Owner will address later; tied to **D0.5** (password retirement). Recorded as spec R3.2 end state + `tasks.md` 2.6 (deferred). |
| 2026-12-27 | v3.14: **Task 2.6 shipped — passkey-first login (frontend).** `frontend/src/pages/Login.tsx` now shows the **"Sign in with a passkey" button as the primary control**; the email/password form is a **transitional fallback (D0.5)** — hidden by default when passkeys are supported, revealed via a secondary link or shown automatically when passkeys are unavailable. i18n keys added (nl/en: `usePasswordInstead`, `backToPasskey`; `secureLoginInfo` reworded). `Login.test.tsx` 12/12, eslint clean. **The email field stays** — `signInWithPasskey(email)` needs it; truly formless waits on autofill (2.1) + email-code (Phase 5). |
| 2026-12-27 | v3.15: **Phase 2 complete (autofill + enrolment discipline).** Login email field now carries `autocomplete="username webauthn"`; the explicit passkey button is the primary/fallback control; added `passkeyStronger` + `passkeyUnsupported` hints (nl/en); enrolment verified **Settings-only** (no auto-prompt). **Conditional-mediation autofill is NOT achievable** — Amplify 6.16 has no conditional path (`getPasskey` = plain `navigator.credentials.get({publicKey})`) and Cognito `USER_AUTH` needs a username (no server-issued options); recorded in design §4 + ADR 0012. Tests: `Login.test.tsx` 15, `authTranslations.test.ts` 2 (nl/en parity); eslint clean; tsc clean for changed files. |
| 2026-12-27 | v3.16: **Sequencing corrected — passwordless NOW, no adoption gate.** Sign-in = **passkey (primary) + email + code** (the fallback/bootstrap for a device with no passkey) → on code acceptance **immediately offer passkey creation**; the **password factor is removed** (task 2.7). **D0.5 updated:** no "adoption complete" gate — **Phase 5 (native `EMAIL_OTP`)** is the only prerequisite, then 2.7. **Flagged:** email-code deliverability becomes the lock-out risk (no password fallback), and the admin-created **temp-password / invitation** flow (`tenant_provisioning_admin_user.py`, onboarding) becomes vestigial → needs the onboarding spec to switch new-user bootstrap to the email-code path. |
| 2026-12-27 | v3.17: **Phase 5 implemented (email + code).** Frontend: `aws-exports.ts` `passwordless.emailOtpEnabled`; `Login.tsx` **"Email me a code"** → code-entry → **offer passkey creation** (resend + back links); `authService` `signInWithEmailCode`/`confirmEmailCode`. Infra: `cognito.tf` `AllowedFirstAuthFactors=[PASSWORD,WEB_AUTHN,EMAIL_OTP]` (script_version→3). **TEST pool applied + verified**; **prod apply pending** (plan = 1 `null_resource` replace). i18n keys (nl/en) + parity test; `Login.test.tsx` 18. **Password kept as the safety net** — 2.7 (remove password UI) runs after the owner verifies email-code delivery. |
| 2026-12-27 | v3.18: **Task 2.7 done — passwordless login shipped (frontend).** `Login.tsx` is now **passkey (primary) + email-code** only: the password field/submit, the `usePasswordInstead`/`backToPasskey` links, the `forgotPassword`/`resetPassword` flow and the `newPasswordRequired` view are removed; dead i18n keys + the `forgotPassword`/`newPassword` namespaces pruned (nl/en), `login.backToLogin` added. `Login.test.tsx` 8 (incl. "does NOT render the retired password UI"); 4 obsolete integration tests removed; **67/67** across the 7 affected files; eslint clean; tsc clean. The `email` field is retained (conditional autofill is N/A on Amplify 6.16). |
| 2026-12-27 | v3.19: **Login copy de-duplicated.** Removed the redundant info alert (`login.secureLoginInfo`, which repeated the email-code idea). The email-code action is now a **link** beneath the passkey button with a single hint: **"Als u geen passkey heeft (of vergeten bent): vraag hier een nieuwe eenmalige login code aan (u ontvangt deze in uw e-mailbox)."** (new keys `login.emailCodeHint` / `login.emailCodeAction`, nl/en). A solid **"E-mail mij een code"** button remains only when passkeys are unsupported. 67/67 tests; eslint/tsc clean; parity test updated. |
| 2026-12-27 | v3.20: **Email-code + passkey flow verified end-to-end on TEST.** Owner confirmed: "E-mail mij een code" → code arrives → enter code → **passkey created**. Login on TEST is now fully passwordless (passkey + email code). **Prod sequencing:** apply the `cognito.tf` change (adds `EMAIL_OTP` to the prod pool — held plan = 1 `null_resource` replace) **before/with** the frontend `test`→`main` promote, or the email-code button would fail in prod. Onboarding dependency still open: the admin temp-password/invitation flow is vestigial; new-user bootstrap should move to the email-code path. |
| 2026-12-27 | v3.20: **Email-code + passkey flow verified end-to-end on TEST.** Owner confirmed: "E-mail mij een code" → code arrives → enter code → **passkey created**. Login on TEST is now fully passwordless (passkey + email code). **Prod sequencing:** apply the `cognito.tf` change (adds `EMAIL_OTP` to the prod pool — held plan = 1 `null_resource` replace) **before/with** the frontend `test`→`main` promote, or the email-code button would fail in prod. Onboarding dependency still open: the admin temp-password/invitation flow is vestigial; new-user bootstrap should move to the email-code path. |
| 2026-12-27 | v3.21: **Phase 3 done (borrowed-device / cross-device).** Cross-device (hybrid/QR) is the standard WebAuthn path (no code); the browser offers it when there is no local passkey. Added the **"Use your phone"** hint (`login.passkeyUsePhone`, nl/en) under the passkey button. **Fallback where hybrid is unavailable = the email-code path** (password retired) — closes the browser-matrix open item's "fallback" question. No passkey is ever created on a borrowed device (enrolment is Settings-only). 68/68 tests; eslint/tsc clean. **Onboarding follow-up note added** to `onboarding-initial-admin-user` (new-user bootstrap moves to email-code; no temp password). |
| 2026-12-27 | v3.22: **Phase 4 done (shared-device session hardening).** New `config/sharedDevice.ts` — a **per-tab** flag switches Amplify's Cognito token storage to `sessionStorage` (`cognitoUserPoolsTokenProvider.setKeyValueStorage`), applied at bootstrap + a **login checkbox** ⇒ **closing the tab ends the session**. New token-less `POST /api/auth/clear-site-data` emits `Clear-Site-Data: "cache","cookies","storage"` (custom-header guarded so no cross-site POST can trigger it), called best-effort from `AuthContext.logout()`/`logoutEverywhere()`. Backend test `test_clear_site_data.py` + route-coverage allowlist updated. **69/69 frontend; 6/6 backend; eslint/tsc clean.** Task 4.5 (reauth on a new device) left design-only. |
| 2026-12-27 | v3.23: **Shipped to `test` + prod infrastructure applied (Phases 5/8).** PR **#394** (`feat/passwordless-pool-a-login`) merged into `test` after **6/6 required checks** passed (Backend Gate + CodeQL + GitGuardian). Prod `cognito.tf` applied with the reviewed saved plan (**1 `null_resource` replace**): `AllowedFirstAuthFactors=[PASSWORD,WEB_AUTHN,EMAIL_OTP]` is now live on `eu-west-1_Hdp40eWmu`. **Regression found and fixed same-day:** the script's `update-user-pool` also blanks `AutoVerifiedAttributes` (the same replace-the-whole-config trap as `LambdaConfig`) — email auto-verification was lost by the apply, then restored via the CLI (live `LambdaConfig` passed back) and fixed **in-script** (`script_version → 4` now passes `--auto-verified-attributes email`). Verified live: factors + `AutoVerified=[email]` + PreTokenGen trigger + MFA `OFF` + RP ID intact; `terraform plan` = **No changes**. Phase **8.3** manual smokes done (cross-device QR from a phone; shared-device logout purge). Remaining: **8.4** `test`→`main` promote (then the prod smoke + spec archive). |
| 2026-12-27 | v3.24: **Full Test Suite dispatch on `test` caught a stale i18n assertion.** Steering 43's pre-promote FTS (`full-test-suite.yml`, `scope=all`, run `52141077985`) was **green** for backend-lint + backend tests + SAM, but the frontend plane failed: **1 failed / 399 passed** — `src/i18n.test.ts` still asserted `auth:login.passwordLabel`, a key the password-UI retirement (task 2.7 / ADR 0012) removed. The frontend suite is **not** a per-PR gate, so this had slipped through the phase PRs. Fixed in PR **#396** (test now asserts `signInWithPasskey` + `emailCodeButton`); re-verified by a `frontend`-scope FTS dispatch (run `52142438645`) — **green**. A full-scope dispatch on the tip (run `52143395294`) is **green across all four planes** (frontend · backend · backend lint · SAM), so the `test`→`main` gate is satisfied. |
| 2026-12-27 | v3.25: **Promoted to production.** `test`→`main` via PR **#398** (merge `61cfd4bd`; 18 commits) after the pre-promote Full Test Suite was green across all four planes; the `main` push ran `deploy-frontend.yml` — **build + deploy success**. The passwordless Pool A login (passkey + email code) + session hardening + the `EMAIL_OTP` / auto-verify infra fix are therefore live in **PRODUCTION**. Remaining: the owner's PROD smoke, then archive `Common/Cognito/cognito-token-hardening` per steering `40`. |
| 2026-12-27 | v3.26: **End-user documentation updated for passwordless.** After the promote, the user-facing docs that still described a password were brought in line with the shipped UI: `docs/docs/getting-started/first-login.md` + `.en.md` (sign-in = passkey or one-time email code; shared-device option; cross-device "use your phone"; passkey revocation via Settings; 24 h session), a new **December 2026** section in `changelog.md` + `.en.md`, and the contradicting "change your password" lines in `faq.md`/`.en.md` + `zzp/apparaten.md`/`.en.md`. The outdated login screenshot was removed; a fresh capture is a follow-up. |

---
*Sources: code investigation plus **live production measurements** on 2026-12-10 — frontend, backend,
`infrastructure/`, `sam/`, and the installed `@aws-amplify/*`, `waitress` and
`mysql/connector/pooling.py` packages; read-only `information_schema.processlist` / `SHOW GLOBAL STATUS` /
server variables through `backend/scripts/railway-db.sh`; the public `GET /api/health` of the Railway
backend. No design committed, no production setting changed.*