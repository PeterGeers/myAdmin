---
inclusion: auto
---

# Commands & Environment

Pull into context with `#commands` when you need build/run/test commands or environment setup.

## Frontend

```bash
cd frontend
npm start                    # Vite dev server (port 3000)
npm test                     # Vitest (watch mode)
npm run test:run             # Vitest (single run, CI)
npm run test:e2e             # Playwright E2E tests (test:e2e:ui = UI runner)
npm run lint                 # ESLint (flat config)
npm run build                # tsc + Vite production build (build:ci skips tsc)
npm run preview              # Serve production build locally
```

## Backend

```bash
cd backend
source .venv/bin/activate     # Activate venv (WSL/Linux)
python src/app.py             # Flask server (port 5000)

pytest                        # All tests (tests/unit/ | tests/api/ | tests/integration/)
pytest tests/unit/            # Unit tests only (test_maintenance/ adds the framework suite)
pytest --cov=src tests/       # With coverage
```

> **Do NOT run the full suite locally.** `tests/unit` alone is 8,219 tests (33 `slow`-marked; one
> property file is 223 s). Use the Scoped Runner below for a change, or when the whole tree is genuinely
> wanted `pytest tests/unit -n auto -m "not slow"` (xdist; skips the >10 s tier). The full run belongs to
> CI: the nightly Full Test Suite (daily on `main` + dispatch on `test` before a promote — steering `43`).
> Steering `34` carries the rule.

## Test Maintenance Tools (the local path — run from the project root, not `backend/`)

```bash
python -m backend.scripts.test_maintenance.scanner                       # health scan (mock/drift/compliance)
python -m backend.scripts.test_maintenance.scanner --maintenance-session # prioritised fix list by root cause
python -m backend.scripts.test_maintenance.scanner --baseline            # record current failing tests
python -m backend.scripts.test_maintenance.scanner --frontend-only       # frontend-only scan
python -m backend.scripts.test_maintenance.scoped_runner --git-diff      # tests affected by changes
python -m backend.scripts.test_maintenance.scoped_runner <src_file>      # a specific source file
python -m backend.scripts.test_maintenance.scoped_runner --full          # full run
```

## Shipping a change (any change, incl. `.kiro` docs)

```bash
# branch -> commit -> PR -> auto-merge (lands on green); NEVER push to test/main — no bypass actor
git switch -c chore/<slug> && git add <paths> && git commit -m "<msg>" && git push -u origin chore/<slug>
gh pr create --base test --fill && gh pr merge --auto --merge   # --auto = no polling/patience needed

# Promotion to production: ONE test -> main PR (owner-run merge; inert when only .kiro/** changed)
gh pr create --base main --head test --title "promote(test): <what changed>"
```

Batch it: spec status flips/archives ride the NEXT promote; only a release justifies one (steering `43`).

## Docker / Database / Railway

```bash
# Local Docker (MySQL 9.4 + backend + dynamodb-local)
docker-compose up -d            # start all (add --build to rebuild)
docker-compose down             # stop all
docker-compose logs -f backend  # tail backend logs

# Local MySQL
mysql -u <LOCAL_DB_USER> -p                            # connect
python backend/scripts/database/fix_database_views.py  # run migrations

# Railway (production) — wrapper maps RAILWAY_DB_* from .env → DB_* for ONE command,
# so local Docker config is untouched
PYTHONPATH=backend/src backend/scripts/railway-db.sh python backend/scripts/verify_schema.py
backend/scripts/railway-db.sh -q "SELECT COUNT(*) FROM mutaties"      # raw SQL
backend/scripts/railway-db.sh -f backend/sql/migration.sql            # run a .sql file
```

Railway backend: `https://<RAILWAY_APP>.up.railway.app`. For Railway MySQL connection details and
migration how-to, use the `#database` skill. (Replaced the retired `railway-sql.ps1` /
`railway-run.ps1` — the project moved off Windows PowerShell to Linux/WSL.
`connect-railway-backend.ps1` (local frontend → Railway backend API) is the last remaining
PowerShell helper.)

## Environment Configuration

Both frontend and backend use `.env` files — copy `.env.example` to `.env`.

- **Backend:** `TEST_MODE` (test/production DB switch); `DB_HOST` / `DB_USER` / `DB_PASSWORD` /
  `DB_NAME` (DB connection); `SNS_TOPIC_ARN` / `AWS_REGION` (AWS notifications);
  `OPENROUTER_API_KEY` (AI invoice extraction, optional); `CREDENTIALS_ENCRYPTION_KEY` (tenant
  credential encryption).
- **Frontend** (Vite `VITE_` prefix, read via `import.meta.env`): `VITE_API_URL`;
  `VITE_COGNITO_USER_POOL_ID` / `VITE_COGNITO_CLIENT_ID` / `VITE_COGNITO_DOMAIN` / `VITE_AWS_REGION`
  (Cognito); `VITE_REDIRECT_SIGN_IN` / `VITE_REDIRECT_SIGN_OUT` (OAuth redirects); `VITE_DOCS_URL`.
