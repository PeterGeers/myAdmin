# Runbook — Flask + MySQL resource posture

**Spec:** `.kiro/specs/Common/flask-mysql-resource-posture/` (session-hardening **B3** / issue **A4**)
**Answers the question:** "the backend or MySQL uses a lot of memory — is it sessions?"

**Short answer: no.** The backend keeps **no per-user state**; a logged-in user costs the process zero
bytes and `signOut()` never reaches it. What *was* real is a fixed connection pool that was three times
larger than the server's concurrency, plus a health page that denied it.

---

## 1. The pool

One pool per process, sized from **`DB_POOL_SIZE`** (default **5**, valid 1–32).

```
pool must be >= the concurrency the process can reach, and no larger
production: waitress-serve, 1 process, 4 threads  =>  pool 5
```

Checkout is a **non-blocking** `queue.get`: an undersized pool raises `PoolError` under load instead of
waiting. That is why the default is 5 and why boot logs a warning when `DB_POOL_SIZE < 4`.

Before/after (production, 2026-12-10 → after B3):

| Probe | Before | After |
| --- | --- | --- |
| `processlist` rows from the backend | **35** configured (`Sleep`, opened at boot); **18-19 observed** live 2026-12-11 | **5 per process** |
| `Max_used_connections` peak | 71 (~2 × 35 during deploy overlap; still 71 on 2026-12-11) | **11** after a 30-request burst locally |
| `/api/health` → `scalability.manager_active` | `false` (**wrong**) | `true` |
| `/api/health` → `database` block | absent | `{pool_kind, pool_size, threads_connected, idle_connections}` |
| startup log | `📊 Database Pool: 20 connections` + `⚠️ Scalability Manager disabled to avoid database pool issues` | `database pool: manager size=5` + `📊 Database Pool: 5 connections` + `mutaties cache eviction sweeper started (interval 300s)` |

**Status of the "After" column:** verified on the local TEST plane on 2026-12-11 (container restarted,
`DB_POOL_SIZE` unset ⇒ default 5, 30 parallel `/api/health` ⇒ 30 × 200, no `PoolError`). Production's
column is filled in **after the promote** (§7).

**Why the local box counts 10 idle, not 5:** `FLASK_DEBUG=true` runs the werkzeug reloader, so there are two
`python src/app.py` processes (PID 7 parent, PID 19 child — only the child carries `WERKZEUG_RUN_MAIN=1`),
each holding its own pool of 5. Per process the pool is 5. Production runs **one** `waitress-serve` process,
so there the pass criterion is exactly 5. Do not read the local 10 as a leak.

## 2. Reading `/api/health`

```json
"database": {
  "pool_kind": "manager",
  "pool_size": 5,
  "connections_alarm_per_instance": 6.0,
  "connections_alarm_formula": "pool_size x live_instances x 1.2",
  "threads_connected": 5,
  "idle_connections": 4
}
```

| Field | Meaning |
| --- | --- |
| `pool_kind` | `manager` (scalability manager built the pool) or `legacy` (fallback pool). If this ever reads `unknown`, no pool exists yet |
| `pool_size` | the configured value both builders use (`DB_POOL_SIZE`) |
| `threads_connected` | MySQL's `Threads_connected` **server-wide** — includes an operator's probe session |
| `idle_connections` | `Sleep` connections **of this process** (same client host as the request). `CURRENT_USER()` returns the GRANT host (`user@%`), so a user-only filter counts probes too |

## 3. The alarms

| Alarm | Expression | What it means |
| --- | --- | --- |
| Connections | `Threads_connected > pool_size × live_instances × 1.2` sustained | a pool that grew or an instance count change. **Deploy overlap is expected** (2 instances × 5 = 10 ≤ 12) |
| Memory | `process.rss_mb > MEMORY_ALERT_THRESHOLD_MB` (default 512) | the signal for a genuine leak. A restart clears it (see §4) |

**Do not** alarm on "users": 70 connections once read as "many users" when it was two instances of a
35-connection pool. Use the formula.

## 4. Process lifecycle (decided)

Production runs **`waitress-serve`**, one process, 4 threads, **no worker recycling** (`backend/railway.toml`).
gunicorn is **not installed**; its `src/gunicorn.conf.py` (workers 8 × threads 25 = "200 concurrent") was
**deleted** because it never ran. Consequence, accepted: there is no automatic restart safety net — a
genuine leak needs a restart. If gunicorn is ever adopted, threads and `DB_POOL_SIZE` must move together.

## 5. The InnoDB buffer pool (decided: keep 1 GB)

`innodb_buffer_pool_size = 1 GB` is **the** dominant MySQL memory item and is **configuration, not
connections**. Decision: keep it. Revisit only with a measurement:

> **Everything in §1–§5 describes PRODUCTION (Railway MySQL), not the dev box.** The local Docker
> MySQL runs its own tuning — 512 MB buffer pool, 100 connections, 256 MB temp tables, and
> `lower-case-table-names` 0 (its config's `2` is discarded because the datadir volume is case
> sensitive) — per `.kiro/specs/Common/Docker local/mysql-connection-pool-fix/` §1.1 "As built".
> Do not compare a developer machine against the table in §1.

```sql
SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_buffer_pool_reads','Innodb_buffer_pool_read_requests');
-- hit ratio = 1 - reads/read_requests ; below ~0.99 under normal load justifies a second look
```

## 6. Why logout does not help

Idle logout, the 24-hour ceiling and "log out everywhere" act on the **browser and Cognito**. The backend
verifies a JWT per request and keeps nothing. If memory is high, look at §3 — not at sessions.

## 7. Verification (read-only)

```bash
PATH=backend/.venv/bin:$PATH backend/scripts/railway-db.sh -q \
  "SELECT command, COUNT(*) n, MIN(time) oldest_s FROM information_schema.processlist GROUP BY command"
PATH=backend/.venv/bin:$PATH backend/scripts/railway-db.sh -q \
  "SHOW GLOBAL STATUS WHERE Variable_name IN ('Threads_connected','Max_used_connections','Connections')"
curl -s https://<backend-host>/api/health | python -m json.tool
```

**Pass:** idle connections == `DB_POOL_SIZE` **per process**; a deploy leaves nothing behind from the old
instance; `Max_used_connections` ≤ `pool_size × instances`; the health `database` block matches the
processlist.

**A dev box shows 2 × `DB_POOL_SIZE`** (`FLASK_DEBUG=true` ⇒ werkzeug reloader ⇒ parent + child, each with
its own pool). That is expected, not a leak. Production is a single `waitress-serve` process ⇒ exactly 5.

Local TEST-plane run (2026-12-11, container restarted, `DB_POOL_SIZE` unset):

```bash
docker restart myadmin-backend-1
docker logs myadmin-backend-1 --tail 400 | grep -iE 'database pool:|eviction sweeper'
curl -s http://localhost:5000/api/health | python3 -m json.tool   # -> database block
for i in $(seq 1 30); do curl -s -o /dev/null -w '%{http_code}\n' http://localhost:5000/api/health & done | sort | uniq -c
docker exec myadmin-backend-1 ps -ef                              # why 2 pools: reloader parent + child
```

Result: `manager size=5` · sweeper started · 30 × `200` · `Max_used_connections` 11 · `idle_connections` 8
of `threads_connected` 10 (two processes × 5).

## 8. Rollback

Unset `DB_POOL_SIZE` (back to the built-in default) or revert the code. Nothing migrates, nothing is
dropped; the pool is rebuilt on the next start.