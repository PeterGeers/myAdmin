# Flask + MySQL resource posture — Design (B3)

**Scope:** §B.3 controls D1–D8. Operator-facing only; no query, cache-semantics or feature change.

## 1. Where the connections come from today (verified in the tree)

| Fact | Location | Consequence |
| --- | --- | --- |
| `db_pool_size = 20`, plus 10 readonly and 5 analytics pools | `backend/src/scalability_manager.py:45-46, 127, 142, 173` | **35** connections, eagerly filled at import |
| No env override anywhere | grep: no `DB_POOL_SIZE` in `src/` | the size can only be changed by editing code |
| `_use_scalability = True` | `backend/src/database.py:23` | the manager **is** built on first use |
| `scalability_manager = None` with a printed "disabled" warning | `backend/src/app.py:138-146` | cosmetic: a local name, not the flag |
| `_initialize_scalability_manager()` builds it when `_use_scalability` | `backend/src/services/database_connection.py:161-174` | the real decision point |
| legacy pool `pool_size: 10` | `backend/src/database.py:44` | a second hard-coded size |
| `/api/health` → `manager_active = scalability_manager is not None` | `backend/src/routes/system_health_routes.py:203` (+ setter `:36-39`) | reports **false** while 35 connections are open |
| Production start: `waitress-serve --host=0.0.0.0 --port=$PORT src.wsgi:app` | `backend/railway.toml:7`, `requirements.txt:18` | 1 process, 4 threads, no recycling; gunicorn not installed |
| `_evict_inactive()` called only from `get_data()` | `backend/src/mutaties_cache.py:126, 190` | an idle tenant's cache never gets swept |

**Sizing rule (the one number to document).** The pool must be ≥ the concurrency the process can reach
and no larger: `waitress --threads=4` ⇒ pool **5**. Raising threads without raising the pool produces
`PoolError` immediately, because checkout is a non-blocking `queue.get`.

## 2. Target state per control

| # | Control | Change | Effect |
| --- | --- | --- | --- |
| **D1** | One pool, env-sized | `ScalabilityConfig.db_pool_size` reads `DB_POOL_SIZE` (default **5**, clamped 1–32); readonly/analytics pools collapse onto the primary pool for a 4-thread process (keep the classes, one connection set) | 35 → 5 connections/instance; deploy peak 71 → ≤10 |
| **D2** | Make the switch real | `database_connection._initialize_scalability_manager` reads **one** flag (`_use_scalability`); `app.py` stops pretending, logs `database pool: legacy|manager size=N` once, and passes the real object to health | health and logs agree with reality |
| **D3** | Honest health | `/api/health` gains `database: {pool_kind, pool_size, threads_connected, idle_connections}` from `information_schema.processlist` / `SHOW GLOBAL STATUS`, cached 30 s; `scalability.manager_active` becomes accurate | an operator can see the pool |
| **D4** | Alarm on instances | alarm expression documented and set to `pool_size × instances × 1.2`, with the deploy-overlap exemption | 70 reads as two instances, not "more users" |
| **D5** | Buffer pool | **keep** 1 GB; document `Innodb_buffer_pool_reads / read_requests` as the revisit trigger | no blind config change |
| **D6** | Lifecycle | waitress documented as the production server (no recycling); any `gunicorn.conf.py`/gunicorn numbers deleted or corrected | no fictional 8×25 concurrency |
| **D7** | Cache sweep | `_evict_inactive()` is also driven by a process-owned 300 s daemon sweeper thread — not the scalability manager's timer, which may be disabled | idle-tenant caches are collected |
| **D8** | `wait_timeout` | **no change** | avoids a pointless edit |

### 2.1 Why collapse the three pools

Three pools exist so read-only and analytics traffic cannot starve primary checkouts. With **one process,
four threads and a single MySQL instance**, there is nothing to isolate: 35 connections for 4 threads is
30 idle sessions. If reads ever move to a replica, the split returns *then*, sized from the same env var.

### 2.2 What D1 does NOT buy

- Not the 1 GB InnoDB buffer pool (D5) — that is MySQL configuration.
- Not the ~208 MB backend RSS — that is Python + pandas + caches, not connections.
- Nothing to do with sessions: logout, idle timeout and `global signOut` never touch this process.

The win is ~30 idle connections (≈40–50 MB on the MySQL side) and a health page that stops lying.

## 3. Code changes (file by file)

| File | Change |
| --- | --- |
| `backend/src/scalability_manager.py` | `ScalabilityConfig.db_pool_size` from `DB_POOL_SIZE` (default 5, clamped 1–32); readonly/analytics resolve to the primary pool; one `pool_size` field reported |
| `backend/src/database.py` | legacy `pool_size` also from `DB_POOL_SIZE`; `_use_scalability` remains the single flag |
| `backend/src/services/database_connection.py` | log the chosen kind + size once; expose `pool_kind`/`pool_size` for health |
| `backend/src/app.py` | delete the cosmetic `scalability_manager = None`; pass the real object to `set_scalability_manager(...)`; one startup line |
| `backend/src/routes/system_health_routes.py` | add the `database` block (cached 30 s); fix `manager_active` |
| `backend/src/mutaties_cache.py` | call `_evict_inactive()` from the maintenance timer |
| `backend/gunicorn.conf.py` (if present) | delete, or correct + mark unused |
| `backend/.env.example` | document `DB_POOL_SIZE` (default 5, must be ≥ waitress threads) |

No API route changes, no response-shape change outside the additive `database` block.

## 4. Error handling

| Situation | Behaviour |
| --- | --- |
| `DB_POOL_SIZE` invalid (`0`, `abc`, `99`) | boot fails fast with a clear message (never silently clamp up) |
| `DB_POOL_SIZE` < waitress threads | boot logs a **warning** (checkout is non-blocking → `PoolError` under load) |
| pool exhausted at runtime | existing 5xx envelope; no unbounded fallback connection |
| `processlist` unreadable for health | `database` block reports `unknown` fields, health still 200 |

## 5. Tests

| Layer | File | Covers |
| --- | --- | --- |
| Unit | `backend/tests/unit/test_scalability_pool_sizing.py` | default 5, env override, clamp/validation, readonly+analytics collapsed |
| Unit | `backend/tests/unit/test_health_database_block.py` | `pool_kind`, `pool_size`, `threads_connected`, `idle_connections`, the 30 s cache, `manager_active` truth |
| Unit | `backend/tests/unit/test_mutaties_cache_sweep.py` | `_evict_inactive` is scheduled by the timer (not only by `get_data`) |
| Unit | `backend/tests/unit/test_database_flag_single_source.py` | the flag is read at the creation point; `app.py` no longer fakes a `None` |

## 6. Verification (read-only; run before and after, record in the runbook)

```bash
PATH=backend/.venv/bin:$PATH backend/scripts/railway-db.sh -q \
  "SELECT command, COUNT(*) n, MIN(time) oldest_s FROM information_schema.processlist GROUP BY command"
PATH=backend/.venv/bin:$PATH backend/scripts/railway-db.sh -q \
  "SHOW GLOBAL STATUS WHERE Variable_name IN ('Threads_connected','Max_used_connections','Connections')"
curl -s https://<backend-host>/api/health | python -m json.tool
```

**Pass criteria:** idle connections == `DB_POOL_SIZE` (5); a deploy leaves nothing behind from the old
instance; `Max_used_connections` ≤ `pool_size × instances`; health's `database` fields match the
processlist; RSS unchanged (this change does not touch it).

## 7. Decisions

| # | Decision | Alternative rejected | Consequence |
| --- | --- | --- | --- |
| DD1 | One pool, env-sized, default 5 | keep 20/10/5 | 35 → 5 per instance; isolation returns only with a replica |
| DD2 | `_use_scalability` is the only flag; the cosmetic `None` goes | keep both and "document" it | logs and health can no longer disagree |
| DD3 | Health reads `processlist`/`SHOW STATUS` with a 30 s cache | a per-request query | honest numbers without new load |
| DD4 | Keep the 1 GB InnoDB buffer pool, document the revisit metric | shrink it blind | no risk to cache hit ratio |
| DD5 | waitress stays; no recycling; delete dead gunicorn config | migrate to gunicorn now | no migration, but a leak still needs a restart (documented) |
| DD6 | The cache sweep rides the existing timer | a new scheduler | no new moving part |

## 8. Rollout

1. Land the code + tests on `test` (PR gate + FTS).
2. Set `DB_POOL_SIZE=5` in the backend service env (TEST first; production in the promote window).
3. Deploy → watch the processlist for 10 minutes: 5 idle connections, no `PoolError` in logs.
4. Promote `test → main` (own window is allowed for A4, R11.2) and repeat the probe.
5. Record before/after numbers in `docs/runbooks/flask-mysql-resource-posture.md`.

**Rollback:** unset `DB_POOL_SIZE` (back to the previous behaviour) or revert the code commit; nothing
migrates, nothing is dropped.
