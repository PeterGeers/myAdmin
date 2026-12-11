---
inclusion: fileMatch
fileMatchPattern: "backend/**/*.py"
---

# Database Patterns (Flask / MySQL plane)

> Scope: the Flask/MySQL plane only (`backend/**/*.py`). SAM-backed modules persist to DynamoDB (no
> `mysql.connector`, no `DatabaseManager`) — see `35-sam-module-architecture-sam.md` and
> `39-backend-data-access-sam-dynamodb.md`.

## Abstraction layer

All DB access goes through `DatabaseManager`, `dialect_helpers`, `db_exceptions`. No file outside
`database.py`, its extracted `services/database_connection.py`, and `scalability_manager.py` may import `mysql.connector` (guard `ALLOWED_FILES`).

```python
from database import DatabaseManager
from dialect_helpers import dialect
from db_exceptions import DatabaseError, IntegrityError, ConnectionError, OperationalError
```

## DatabaseManager

```python
db.execute_query(query, params, fetch=True)                    # read
db.execute_query(query, params, fetch=False, commit=True)      # write
db.execute_batch_queries([(q1, p1), (q2, p2)], commit=True)     # batch
db.execute_ddl("ALTER TABLE ...")                               # DDL
with db.transaction() as (cursor, conn):                        # multi-statement
    cursor.execute(...)
with db.get_cursor() as (cursor, conn):                         # raw cursor (need conn)
    cursor.executemany(...); conn.commit()
with db.get_cursor_only() as cursor:                            # READ path (no conn)
    rows = cursor.fetchall()
```

**Read-path convention (prevents recurring `RUF059` on an unused `conn`):** use
`get_cursor_only()` for read paths that never touch the connection (delegates to `get_cursor()`,
identical lifecycle/exceptions, yields only the cursor); use `get_cursor()` / `transaction()` only
when you need `conn`; if you must unpack `conn` unused, name it `_conn`; **never migrate a
`transaction()` block to `get_cursor_only()`** — that silently drops the auto-commit.

## Dialect helpers

Use `dialect` instead of raw MySQL syntax: `json_extract`, `json_unquote_extract`, `json_set`,
`json_contains`, `year`, `month`, `quarter`, `current_date`, `current_timestamp`, `date_subtract`,
`date_add`, `date_diff`, `date_format`, `str_to_date`, `ifnull`, `quote_identifier`, `describe_table`,
`get_view_definition`, `list_tables`.

## Exceptions

Catch `DatabaseError` (base), `IntegrityError`, `ConnectionError`, `OperationalError` — never
`mysql.connector.Error`. All carry `error_code`, `original_error`, `__cause__`.

## Migrations

JSON files in `backend/src/migrations/`, applied by `DatabaseMigration.run_all_migrations()`; NOT
auto-applied on startup; the `database_migrations` table tracks applied ones (won't re-run);
idempotency comes from that tracking, NOT SQL syntax. **MySQL 9.4 supports no `IF NOT EXISTS` /
`IF EXISTS` on `CREATE INDEX` / `DROP INDEX`** — use plain `CREATE INDEX idx_name ON t (cols)` and
`DROP INDEX idx_name ON t`. Run command + environments → `#database` skill.

## Public / device writes (ADR 0011)

- The paired-device edge writes through the **same service layer** as the app
  (`TripService.create_trip(…)`), never raw SQL in a route. Mark the row: `source='device'` and
  `created_by='device:<label>'` — a reviewer must be able to tell a device write from an app write.
- `client_uuid` is the replay guard: `UNIQUE(administration, client_uuid)`. A phone retries after a
  tunnel; the edge answers `200` with the same `trip_id`. Do not drop that index — it is what makes
  retrying safe — and do not reuse a uuid for a different payload.
- `zzp_trip_audit.action` is an **ENUM**. A new action (e.g. `device_create`) is added by *appending* a
  value in the `MODIFY COLUMN … ENUM(...)` list, never by reordering or removing: reordering silently
  relabels history. The append is instant (metadata only) on MySQL 9.4.
- These feature schema changes ship as an **idempotent script** in
  `backend/scripts/database/apply_*_migration.py` with a numbered entry in
  `backend/scripts/database/SCHEMA_CHANGES.md`; apply to local Docker MySQL first, and to production
  only inside the promote window (`#database` skill + the feature runbook).
- Rate limiting is **per process** (`shared_limiter`: `Limiter(..., storage_uri="memory://")`).
  Correct as a burst guard for one waitress process — **not** a global quota. If the app ever runs
  more than one process, move the storage to Redis or push the limit to the edge; until then, do not
  document it as a global limit.

## Core rules

- Parameterized queries: always `%s`, never f-string interpolation. Tables `snake_case`, views
  `vw_` prefix, FKs `{table}_id`.
- Environments: `APP_ENV` (`test`|`production`) → ONE resolved DB target, both on schema `finance`
  (no `test_mode`, no schema split); config from env vars, never hardcoded → `#database`.

## Tenant isolation (REQ13 — defense in depth)

Every tenant-scoped table/view supports direct filtering without JOINs.

**New table holding tenant data:** 1) `administration VARCHAR(50) NOT NULL` — no exceptions, even
for child tables; 2) `INDEX idx_administration (administration)`; 3) a composite index for the primary
query pattern (e.g. `idx_admin_parent (administration, parent_id)`); 4) do NOT rely on parent FKs for
scope — `invoice_lines` carries its own `administration`, not one inherited via a JOIN.

**Queries:** every SELECT/UPDATE/DELETE on a tenant-scoped table includes
`WHERE ... administration = %s`; the value comes from `@tenant_required()` through the service layer;
INSERTs include it explicitly. **Views:** include `administration` in the SELECT list and GROUP BY so
consumers can filter directly.

**Why the child column:** a JOIN for access control costs performance and, if forgotten, leaks
cross-tenant data. The `administration` column is deliberate denormalization; the application layer
keeps child == parent.

**Exceptions (no `administration`):** generic/reference tables (`countries`, `database_migrations`), SysAdmin-only system tables, and tables documented as tenant-agnostic.

## Data ownership

Transaction data belongs to the business owner, not the system.

- **Never modify/correct/override existing data** unless the user explicitly requests it.
- **Never hardcode tenant names**; `administration` always flows from `@tenant_required()` or an explicit required parameter. **No silent defaults** — a missing tenant raises.
- **Algorithms interpret data, never alter it** (pattern detection, predictions, analytics).
- Docstring examples use placeholders (`"ExampleTenant"`), never real tenant names.

> Module-plane (DynamoDB) tenancy is the `tenant_id` partition key pinned in the repository —
> **structural only**, there is NO IAM `LeadingKeys` backstop → `23` / `35`.
