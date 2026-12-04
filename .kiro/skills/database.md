---
inclusion: auto
---

# Database Operations

On-demand context for Railway DB connections, migrations, and common database tasks.

> **DynamoDB (SAM plane) note:** this skill covers the Flask/MySQL (Railway) plane. For the module
> plane's DynamoDB tables (`sam-members`, `governance_projection` in `nonprofit-deploy`), beware the
> repo-root `.env` static AWS keys overriding `AWS_PROFILE` (a silent `ResourceNotFoundException`);
> the strip-and-verify invocation is in `41-shell-environment.md`.

## Railway MySQL connection

```
Host: <RAILWAY_DB_HOST>  (public TCP proxy, e.g. *.proxy.rlwy.net)
Port/User/Password: <RAILWAY_DB_PORT> / <RAILWAY_DB_USER> / <RAILWAY_DB_PASSWORD>
Database: finance  (data lives in `finance`; Railway's default `railway` DB is empty)
```

Real values live in the repo-root `.env` (gitignored) under `RAILWAY_DB_*`, or in Railway service
variables — never commit them here.

### Wrapper (recommended)

`backend/scripts/railway-db.sh` maps `RAILWAY_DB_*` onto `DB_*` for a SINGLE command, so the local
Docker config is untouched:

```bash
# from repo root, venv active
PYTHONPATH=backend/src backend/scripts/railway-db.sh python backend/scripts/verify_schema.py
PYTHONPATH=backend/src backend/scripts/railway-db.sh python -c "from database import DatabaseManager; print(DatabaseManager().execute_query('SELECT COUNT(*) c FROM mutaties', None, fetch=True))"
```

It targets the `finance` schema (the only schema the app uses). The legacy `TEST_MODE=true` /
`RAILWAY_DB_NAME=testfinance` escape hatch exists for ad-hoc access to an old `testfinance` schema, but
it is NOT the environment model (see "Environments").

### Connect via bash (WSL)

```bash
mysql -h <RAILWAY_DB_HOST> -P <RAILWAY_DB_PORT> -u <RAILWAY_DB_USER> -p            # interactive
mysql ... -p railway -e "USE finance; SELECT COUNT(*) FROM mutaties"               # one-liner
mysql ... -p railway < sql/migration.sql                                          # SQL file
```

### Python script against Railway

```bash
cd /home/peter/projects/myAdmin && source backend/.venv/bin/activate
PYTHONPATH=backend/src backend/scripts/railway-db.sh python your_script.py
```

## Migration system

JSON files in `backend/src/migrations/`, applied by `DatabaseMigration.run_all_migrations()`:

```bash
cd backend && source .venv/bin/activate
PYTHONPATH=src python -c "from database_migrations import DatabaseMigration; DatabaseMigration().run_all_migrations()"
```

- NOT auto-applied on startup — run manually; the target is selected by `APP_ENV` / `DB_*` (there is
  no `test_mode` argument).
- `database_migrations` tracks applied migrations (won't re-run) — idempotent via tracking, not SQL.
- **MySQL 9.4: no `IF NOT EXISTS` on `CREATE INDEX`, no `IF EXISTS` on `DROP INDEX`** — use plain
  `CREATE INDEX idx_name ON t (cols)` / `DROP INDEX idx_name ON t`.

## Common queries

```sql
SELECT * FROM database_migrations ORDER BY applied_at DESC LIMIT 10;   -- migration status
SHOW TABLES;  DESCRIBE mutaties;                                        -- schema
SELECT administration, COUNT(*) FROM mutaties GROUP BY administration;  -- per-tenant
SHOW CREATE VIEW vw_mutaties;                                           -- view definition
```

## Local Docker MySQL

```bash
mysql -h 127.0.0.1 -P 3306 -u <LOCAL_DB_USER> -p
docker-compose exec mysql mysql -u <LOCAL_DB_USER> -p
```

## Environments (APP_ENV + resolved target)

ONE selector, `APP_ENV` (`test` | `production`), from which the Environment_Resolver derives a single
resolved DB **target**. No `test_mode` flag and no `finance`/`testfinance` split — the schema is
`finance` in BOTH; TEST and PRODUCTION differ by resolved target + credentials.

| | TEST (`APP_ENV=test`) | PRODUCTION (`APP_ENV=production`) |
| --- | --- | --- |
| resolved via | `DB_HOST_TEST` / `DB_PORT_TEST` / `DB_USER_TEST` / `DB_PASSWORD_TEST` | `DB_HOST` / `DB_PORT` / `DB_USER` / `DB_PASSWORD` |
| current host | local Docker (127.0.0.1:3306) | Railway proxy (`<RAILWAY_DB_HOST>:<RAILWAY_DB_PORT>`) |
| schema | `finance` | `finance` |

Railway provisions a default empty `railway` database — the app's data lives in `finance`. The
operational mapping is non-normative (targets can be relocated by changing the resolver config). The
legacy `TEST_MODE` / `testfinance` hatch is NOT this model.
