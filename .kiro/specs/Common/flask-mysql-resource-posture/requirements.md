# Flask + MySQL resource posture — Requirements (B3 / issue A4)

**Status:** Draft · owner scope: **B3 only** (session-hardening §B.3, controls D1–D8)
**Trigger:** `.kiro/specs/myBacklog/_archive/session-hardening.md` **§B.3**, issue **A4**
**Delivers:** the backend stops holding 35 idle database connections per instance and starts *reporting*
what it actually holds. No feature, no UI, no identity change.

## 0. Scope

**In scope (D1–D8):** pool sizing and count · make the "scalability manager disabled" switch real or
remove it · an honest `/api/health` database section · an alarm that reflects instances · a documented
InnoDB buffer-pool decision · a decided process lifecycle (and removal of dead config) · the cache sweep
on the maintenance timer · leave `wait_timeout` alone.

**Out of scope:** any change to query behaviour, caching semantics, module logic, sessions/identity
(A1/A2/B2), hosting plan size, or MySQL plan. No new AWS resource.

**Why this is not B2:** B2 minted a credential for a phone. This is the operator-facing fix for "the
backend/MySQL eat memory" — measured, not guessed (§2).

## 1. The measured problem (production, 2026-12-10, read-only)

| Probe | Result | Meaning |
| --- | --- | --- |
| `information_schema.processlist` | **35** sessions from the backend's private address, all `Sleep`, advancing in lockstep (867 s → 1157 s) | one pool, opened at boot, never recycled |
| `Max_used_connections` / `Threads_connected` | 71 peak / 37 at sample | 71 ≈ two instances × 35 during a deploy overlap |
| `@@max_connections` / `@@wait_timeout` | 151 / 28 800 s (8 h) | the server would hold them 8 h; the client never closes them |
| `@@innodb_buffer_pool_size` | **1 GB** | the dominant MySQL memory item — configured cache, not connections |
| backend `/api/health` | `process.rss_mb 207.9`, caches 0 rows, `scalability.manager_active=false` | **wrong** — the manager is active |

Conclusion: what stays open is a **bounded pool per process** (20 primary + 10 readonly + 5 analytics) plus
a session that nothing ever closes, while the health page denies it. Idle logout (A1) and
`signOut({global:true})` change **nothing** here — the backend keeps no per-user state.

## 2. Requirements

### R1 — One pool, right-sized

1. THE backend SHALL run **one** connection pool, sized from `DB_POOL_SIZE` (env, default **5**).
2. THE pool SHALL NOT be stretched into three independent pools (primary/readonly/analytics) for a
   single-process, 4-thread server.
3. THE configured size SHALL be validated at boot: `1 ≤ size ≤ 32` (mysql-connector cap) and
   `size ≥ waitress threads`, since checkout is **non-blocking** and an undersized pool raises `PoolError`
   under load instead of queueing.
4. WHEN the pool is exhausted, THE backend SHALL fail the request with the existing 5xx envelope and
   SHALL NOT silently open an unbounded connection.

### R2 — The disable switch is real, or it is deleted

1. THE system SHALL have **exactly one** source of truth for "is the scalability manager used".
2. IF the manager is meant to be off, THEN the flag SHALL be enforced where the manager is created
   (`database_connection._initialize_scalability_manager`) and NOT only by a local `None` in `app.py`.
3. THE startup log SHALL state which pool kind is in use, once, and it SHALL match `/api/health`.
4. THE misleading "Scalability Manager disabled to avoid database pool issues" print SHALL be removed or
   made true.

### R3 — `/api/health` tells the truth

1. THE health payload SHALL report, in one `database` section: pool kind (`manager` | `legacy`),
   configured pool size, `Threads_connected` and the count of **idle** connections for this backend.
2. THE counts SHALL be cached briefly (≤ 30 s) or computed cheaply, so a health poll cannot itself add load.
3. THE existing health fields SHALL keep their names and shapes (`process.rss_mb`, the cache counts) —
   additive only, no breaking change for whatever reads it today.
4. `scalability.manager_active` SHALL be true exactly when a manager is actually in use.

### R4 — Alert on instances, not users

1. THE alarm SHALL fire when connections exceed `pool_size × live_instances × 1.2` sustained, and SHALL be
   documented with that formula, so 70 reads as "two instances" rather than "more users".
2. THE existing RSS alert (`MEMORY_ALERT_THRESHOLD_MB`, default 512) SHALL stay and remain the signal for a
   genuine leak.
3. THE alarm SHALL NOT page on a deploy overlap (two instances × pool size is expected).

### R5 — The InnoDB buffer-pool decision is recorded

1. THE spec SHALL state whether `innodb_buffer_pool_size` (1 GB) stays as configured or is reduced, with the
   measurement that would justify revisiting it (`Innodb_buffer_pool_reads / read_requests`).
2. THE decision SHALL appear in the runbook so the next person does not re-litigate it.

### R6 — The process lifecycle is decided, and dead config is gone

1. THE production start command SHALL be documented as **waitress, single process, 4 threads**, with no
   worker recycling — and the consequences stated (no safety net; a leak needs a restart).
2. `gunicorn` SHALL NOT appear as if it were configured: any `gunicorn.conf.py` (or its numbers) SHALL be
   deleted or corrected, since gunicorn is not installed and never runs.
3. IF gunicorn is chosen later, THEN threads and pool size SHALL move together (R1.3).

### R7 — Cache sweep on the maintenance timer

1. `mutaties_cache._evict_inactive()` SHALL run from the existing maintenance timer, not only as a side
   effect of `get_data()`.
2. THE sweep SHALL NOT change cache TTLs or contents that a request would otherwise see.

### R8 — Leave `wait_timeout` alone

1. THE spec SHALL NOT change `wait_timeout`/`interactive_timeout` (28 800 s is already generous; the client
   pool is the part that never closes).

### R9 — Verification and tests

1. Tests SHALL cover: pool sizing/validation, pool kind reported by health, the single-source-of-truth flag,
   and the sweep being scheduled.
2. The change SHALL be verified against production with the read-only probes in §B.3 (processlist,
   `SHOW GLOBAL STATUS`, `/api/health`) **before** and **after**, and the numbers recorded in the runbook.

### R10 — Documentation

1. A runbook section SHALL explain: what the pool is, how to read the health fields, what each alarm means,
   how to restart to clear a leak, and why logout does not affect any of this.

### R11 — CI/CD (steering `43`)

1. No new workflow and no new secret: the change rides the existing PR gate and Full Test Suite.
2. **Release:** this is **A4**, not a session/identity change — it MAY promote on its own `test → main`
   (unlike the session-hardening combine rule, which covers A1/A2/B2/B4b). If the owner prefers one window,
   it joins that promote.
