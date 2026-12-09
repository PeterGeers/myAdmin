---
inclusion: auto
---

# Project Structure

The repo holds both platform planes (see `20-platform-architecture.md`): the Flask/MySQL app
(`backend/`, `frontend/`) and the SAM-backed module plane (`sam/`). The directory tree is the source
of truth — read it, don't restate it; the notes below are what the tree itself can't tell you.

## What lives where (high level)

- `backend/` — Flask backend: `src/` (`routes/` Blueprints, `services/`, `auth/`, `migrations/`,
  `report_generators/`, plus `app.py`/`config.py`/`database.py`); `tests/` (`unit/`/`api/`/
  `integration/`/`database/`/`patterns/` — the connection-guard + isolation fixtures live in
  `tests/unit/conftest.py`); `scripts/` (`analysis/`, `database/`, `data/`, `test_maintenance/`);
  `requirements.txt`.
- `frontend/` — React/TS: `src/` (`components/`, `pages/`, `services/`, `hooks/`, `context/`,
  `types/`, `utils/`); `tests/` (Playwright E2E); `package.json`.
- `sam/` — SAM module plane: `shared/` (vendored verified-JWT + entitlement toolkit, adopted once
  per module); `pretokengen/` (V2 Pre-Token-Generation Lambda + governance readers); `tests/`
  (+ `conftest.py`, `pytest.ini` — run tests from `sam/`); `README.md`.
- Repo root — `infrastructure/` (Terraform IaC, incl. `cognito.tf`); `scripts/` (utility scripts,
  incl. `scripts/local/` DynamoDB seed/teardown); `mysql_data/` (MySQL Docker volume);
  `manualsSysAdm/` (system-admin docs); `.kiro/` (Kiro AI config: specs, steering, hooks, prompts);
  `docker-compose.yml` (MySQL 9.4 + backend + dynamodb-local); `.env` (root env config).

## Specs (`.kiro/specs/`)

Areas, status rules and archiving are owned by `40-spec-workflow.md`; the area map with links is
`.kiro/specs/README.md`. The platform-evolution tree (ADR 0003) is the one whose internal shape is
worth showing: `.kiro/specs/Common/Serverless-applications/multi-tenant/` (`Analysis/` — reasoning
docs, start at `overall_roadmap.md`; then a folder per roadmap step, `s1-prepare-platform/` →
`s4-token-entitlement-projection/`), with the S5 pilot in the Members tree at
`.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/`.

## Naming Conventions

- **Backend:** files `snake_case.py` — classes `PascalCase` — functions `snake_case`; routes are a
  Blueprint with a `_bp` suffix; tests `test_*.py`.
- **Frontend:** components `PascalCase.tsx` — utilities `camelCase.ts`; hooks use the `use` prefix;
  services `camelCase` + `Service` suffix; types `PascalCase` with `Type`/`Interface` suffix.

## File size ceiling (hard)

No non-test source file in `backend/src`, `sam` or `frontend/src` may exceed **800 lines** (strict
`>`: 800 passes, 801 fails). It is ENFORCED, not measured, by
`backend/scripts/check_file_length_ceiling.py` — wired into `pr-gate.yml` (`Static guards`), the nightly
lint job and `.githooks/pre-commit`; that script's constants are the executable definition of "source
file" (tests, barrels, build output, dependencies are never counted). Fix by splitting along a cohesion
seam and keeping the original module as the facade, so every public import still resolves and behaviour
is unchanged. A file that must stay over the ceiling needs a REVIEWED `ALLOW_LIST` entry in the script
(never a suppression comment) and a stale entry FAILS. The advisory half — the 500–800 band, > 1000
"critical", and the mass in lines inside > 500-line files — stays measurement-only in
`prompt-code-quality.md` §1 (`code-quality-maintenance/_archive/file-size-ceiling-guard/` is the spec).

## Key Architectural Patterns

- **Backend (Flask plane):** Blueprint-based routing with a service layer; repository pattern for DB
  operations; multi-tenancy via tenant-context middleware (`administration` key); JWT authentication
  with AWS Cognito; a caching layer.
- **Module plane (SAM):** layered — handler (thin adapter) → domain service → repository → DynamoDB
  (`35-sam-module-architecture-sam.md`); tenant scoping by the `tenant_id` partition key in the
  repository (structural only — no IAM `LeadingKeys` backstop).
- **Frontend:** component composition with custom hooks; Context API for global state; a service
  layer abstracting API calls; comprehensive TypeScript types.
