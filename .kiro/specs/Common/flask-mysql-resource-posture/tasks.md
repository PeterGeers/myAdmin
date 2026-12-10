# Flask + MySQL resource posture — Tasks (B3)

**Estimate:** 1–3 days · **Plane:** backend ops only · **No migration, no new AWS resource**

## Phase 0 — Confirm (~0.25 day)

- [x] 0.1 Owner confirms the two open choices: **release window** (own promote for A4 vs join the
      session-hardening combine) and **waitress stays** (DD5). Defaults: own promote allowed, waitress stays.
      **Decided 2026-12-10: go with defaults** (own promote allowed; waitress stays, no gunicorn migration).
- [ ] 0.2 Record the **before** numbers from §6 of the design (processlist, `SHOW GLOBAL STATUS`,
      `/api/health`) in the runbook stub.

## Phase 1 — Pool sizing (D1, done)

- [x] 1.1 `ScalabilityConfig.db_pool_size` from `DB_POOL_SIZE` (default 5, clamp 1–32, fail fast on junk);
      legacy pool in `database.py` uses the same value.
- [x] 1.2 Collapse readonly/analytics onto the primary pool for a single-process server (keep the classes).
- [x] 1.3 Warn at boot when `DB_POOL_SIZE` < waitress threads; document the sizing rule in `.env.example`.
- [x] 1.4 Unit tests `test_scalability_pool_sizing.py` - **15 tests pass** (default 5, env override,
      fail-fast validation, cap, single-pool aliasing, thread-count warning).

## Phase 2 — Truthful switch and health (D2, D3, done)

- [x] 2.1 Delete the cosmetic `scalability_manager = None` in `app.py`; pass the real object to health;
      one startup line `database pool: <kind> size=<n>`.
- [x] 2.2 `_initialize_scalability_manager` reads only `_use_scalability`.
- [x] 2.3 `/api/health`: additive `database` block (`pool_kind`, `pool_size`, `threads_connected`,
      `idle_connections`) with a 30 s cache; `manager_active` accurate.
- [x] 2.4 Unit tests `test_health_database_block.py` - **10 tests pass** (kind/size/threads/idle,
      30 s cache, failing probe never breaks health, `manager_active` true when a manager exists,
      no `scalability_manager = None` and no "disabled" print in `app.py`). Verified live:
      `{'pool_kind': 'manager', 'pool_size': 5, 'threads_connected': 5, 'idle_connections': 4}`.
      Note: the idle count is scoped to **this process's own host** (`CONNECTION_ID()`), because
      `CURRENT_USER()` returns the GRANT host (`user@%`) — a user-only filter counted an operator's
      probe session as pool connections (first run reported 9 idle for a pool of 5).

## Phase 3 — Alarm and lifecycle (D4, D5, D6, done)

- [x] 3.1 Alarm expression `pool_size × instances × 1.2` documented (and applied where alarms are defined),
      with the deploy-overlap exemption; RSS alert unchanged. **Done in the payload**: `database` now
      carries `connections_alarm_per_instance` (pool_size x 1.2) and `connections_alarm_formula`, so the
      monitor applies the formula instead of guessing. Verified live: `6.0` for a pool of 5.
- [x] 3.2 Record the InnoDB decision (keep 1 GB) and the revisit metric in the runbook.
      **`docs/runbooks/flask-mysql-resource-posture.md`** - the pool, reading the health fields, both alarm
      formulas, waitress/no-recycling, the buffer-pool decision + hit-ratio query, and why logout does not
      help.
- [x] 3.3 Delete or correct any `gunicorn.conf.py` / gunicorn numbers; state waitress as the production
      server with no recycling. **`backend/src/gunicorn.conf.py` deleted** (workers 8 x threads 25 = the
      fictional "200 concurrent"); its `vulture_whitelist.py` block and the CODE_QUALITY.md references
      removed; `validate_scalability.py` no longer tests that file - it now asserts waitress-serve in
      `railway.toml`, the 4-thread => DB_POOL_SIZE>=4 rule, and "no dead gunicorn configuration".

## Phase 4 — Cache sweep (D7, done)

- [x] 4.1 `_evict_inactive()` runs from the existing maintenance timer as well as from `get_data()`.
      **Done, with one recorded deviation:** no maintenance timer exists outside the scalability manager
      (which can be disabled), so `mutaties_cache.start_eviction_sweeper()` owns an idempotent daemon
      thread (300 s interval) started once from `app.py`; `run_eviction_sweep()` is the entry point.
      Riding the manager's timer would have stopped the sweep silently. Verified: the
      `mutaties-cache-sweeper` thread is present after app import.
- [x] 4.2 Unit test `test_mutaties_cache_sweep.py` (scheduled, does not change TTLs).
      **7 tests pass:** evicted-count reporting, a failing sweep is swallowed, zero when nothing is idle,
      the starter runs once, the loop calls the sweep, `app.py` starts it, and `get_data()` still sweeps
      on read (no regression).

## Phase 5 — Docs (5.1 done, 5.2 blocked on production)

- [x] 5.1 `docs/runbooks/flask-mysql-resource-posture.md`: the pool, reading the health fields, what each
      alarm means, restart-to-clear, and **why logout does not affect any of this**. **Written** (with
      before/after table; the "after" column fills in at 6.2/6.4).
- [ ] 5.2 After numbers recorded next to the before numbers.

## Phase 6 — Delivery (steering `43`)

- [ ] 6.1 PR into `test`; Backend Gate + CodeQL + GitGuardian green.
- [ ] 6.2 Set `DB_POOL_SIZE=5` on TEST; deploy; watch 10 minutes of processlist (`5 idle`, no `PoolError`).
- [x] 6.3 Full Test Suite on `test` green. **Run 48672290173 at `0a204b2b`: backend lint, backend full
      suite, frontend full suite and SAM suite — all success.**
- [ ] 6.4 Promote `test → main` (own window per R11.2, unless the owner combines it); production probe +
      smoke: health `database` block matches the processlist.
- [ ] 6.5 Mark this spec `Complete`, archive under `Common/_archive/`, set `.config.kiro` `status: done`,
      update the Common README and session-hardening §B.0/§B.3.

## Gates per phase

| Gate | Command |
| --- | --- |
| Backend scoped | `python -m backend.scripts.test_maintenance.scoped_runner backend/src/scalability_manager.py` |
| Backend lint | `.venv/bin/ruff check src tests` |
| Production probe | `backend/scripts/railway-db.sh -q "..."` (read-only) |
| Never | do not run the full backend suite locally (steering `34`) |
