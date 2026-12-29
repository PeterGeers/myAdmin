# `scripts/onboarding/` — tenant-onboarding tooling

Tooling for onboarding a **tenant** to a **module**. Organized **by module** — the structure
does NOT encode an execution plane, because a module implicitly determines which planes it
touches (the `members` module spans the SAM/DynamoDB data plane, the Flask/MySQL config plane,
and the Cognito identity plane).

Spec: `.kiro/specs/Common/Tenant/tenant-onboarding-tooling/`.

## Layout

```
scripts/
  onboarding/
    README.md                 # this file — the convention
    _lib/                     # shared helpers (NOT tenant/module specific)
      __init__.py             #   package marker (makes _lib importable)
      paths.py                #   repo-root + backend/src on sys.path via a repo-MARKER walk
      tenant_resolver.py      #   tenant secrets loader + named-credentials resolver
    <module>/                 # e.g. members/
      _generic/               #   tenant-agnostic runners (parameterized by --tenant)
        README.md             #     per-runner purpose + usage tracking
      <tenant>/               #   that tenant's COMMITTED config + tenant-specific runners
        README.md             #     (e.g. h-dcn/: config, loaders, the Ledenbestand importer)
  tenants/
    <tenant>/                 # that tenant's cross-module, cross-plane SECRETS (git-ignored)
```

Two separate axes, deliberately kept apart:

- **`onboarding/<module>/_generic/`** — reusable runners. A runner takes `--tenant` and never
  hardcodes a tenant; it reads only generic `sam.<module>.*` code.
- **`onboarding/<module>/<tenant>/`** — a tenant's **committed, version-controlled** config for
  that module (field overlay, scope dimensions, mapping CSV, the ONBOARDING runbook) **plus any
  runners whose payload is tenant-specific** (e.g. h-dcn's Ledenbestand importer and its
  catalog/config seeds live in `members/h-dcn/`, co-located with the config they read).
- **`tenants/<tenant>/`** — a tenant's **git-ignored** onboarding secrets (credentials + IDs),
  shared across every module and plane. See `scripts/tenants/README.md`.

## Current status (files actually present)

This mirrors what is **actually in the tree today** — kept in sync with the folders, not aspirational.
Exactly **one module** exists so far: `members/`.

### Shared helpers — `_lib/`

| File | Purpose |
| --- | --- |
| `__init__.py` | Package marker (makes `_lib` importable). |
| `paths.py` | Robust repo-root discovery (marker walk over `.git` / `backend`+`sam`+`.kiro`) + repo root & `backend/src` on `sys.path`; `import_by_path` for modules in dashed, non-package dirs (e.g. `members/h-dcn/`). |
| `tenant_resolver.py` | Loads `scripts/tenants/<tenant>/secrets.local.json`; resolves the named-credentials map (`credentials.<purpose>.file`) to the absolute co-located path. Precedence: explicit CLI flag > secrets.local.json > named error (no silent default). |

### Module — `members/`

#### `members/_generic/` — tenant-agnostic runners (parameterized by `--tenant`)

| Runner | Purpose | Writes to | When used |
| --- | --- | --- | --- |
| `provision-members-tables.py` | Create the single-table `sam-members` DynamoDB table (PK `tenant_id`, SK `sk`, PAY_PER_REQUEST). Tenant-global (no `--tenant`). | DynamoDB (DDL) | One-time per environment |
| `project-config-to-prod.py` | Seed a tenant's `members.*` config into MySQL, then project to DynamoDB via `ProjectionSync`. Drives the tenant's `../<tenant>/seed-hdcn-members-config.py`. | MySQL + DynamoDB | LIVE — re-run on config change |
| `load-cognito-users.py` | Bulk-load Cognito users from an editable file; assign Members roles via the governance ENDPOINT. `--pool-id` / `--source` required. | Cognito + governance API | Occasional |
| `verify-member-scope-normalization.py` | READ-ONLY check that every stored member `region` (or other scope dim) is canonical against the projected config. | nothing (read-only) | Occasional |
| `cleanup-membernum-guard-rows.py` | Delete per-tenant `membernum#` uniqueness-guard rows (idempotent, re-checks the prefix). | DynamoDB (deletes) | One-off remediation |

#### `members/h-dcn/` — h-dcn committed config + tenant-specific runners/tools

| File | What it is |
| --- | --- |
| `README.md` | Index of the h-dcn folder (config, runners, secrets pointer). |
| `ONBOARDING.md` | The full ordered onboarding runbook + decisions log (source of truth for the protocol). |
| `members_config.json` | SINGLE source of truth (D18) for `members.scope_dimensions` (the 10 regions) + `members.field_overlay`. |
| `members_source_mapping.csv` | The authored source→target mapping contract (one row per sheet column → target / rule / disposition). |
| `members_config_loader.py` | Loads `members_config.json`; builds the region canonicalizer. |
| `members_mapping_loader.py` | Parses + validates `members_source_mapping.csv` (drift + orphan guards vs the config). |
| `backfill-hdcn-members.py` | gsheet → `sam-members` sync (the recurring member import; `--reconcile` = upsert + absence sweep). |
| `seed-hdcn-members-config.py` | Author h-dcn's `members.scope_dimensions` + `members.field_overlay` params in MySQL (idempotent upsert). |
| `onboard-hdcn-members.sh` | One-command runner: seed config → dry-run → apply `--reconcile` (dedup-guarded). |
| `verify-hdcn-members.py` | Read-only table-vs-source verification (counts, duplicates, drift). |
| `cognito-users.sample.json` | Sample input for `../_generic/load-cognito-users.py`. |
| `docs/hdcn-sam-members-field-mapping.md` | The h-dcn field-mapping table (fixed / calculated / overlay fields, labels, CSV mapping, DynamoDB keys). |
| `User-manuals/` | Two short introduction manuals (NL) for the tenant's members staff — `Members_CRUD` (regio-all) and `Members_Export` (one region) — as Markdown source plus Google Drive-ready self-contained HTML/PDF with the H-DCN logo. See `User-manuals/README.md`. |
| `html_templates/aanmeldingbevestiging.html` | NL membership-confirmation email ("Welkom bij H-DCN"). |
| `html_templates/referrals-for-hdcn.html` | Reusable social/website footer block (Facebook · Website · Instagram) for h-dcn mails. |

### Secrets — `scripts/tenants/`

| Path | Committed? |
| --- | --- |
| `scripts/tenants/README.md` | committed — the policy |
| `scripts/tenants/h-dcn/secrets.example.json` | committed — non-secret template |
| `scripts/tenants/h-dcn/secrets.local.json` (+ co-located credential files) | git-ignored — real values |

## Conventions

- **Robust paths (R4).** Runners find the repo root by walking up to a marker (`.git`, or the
  `backend`+`sam`+`.kiro` combination), not by counting `../` levels — so a script survives being moved to any depth. Repo-root +
  `backend/src` go on `sys.path` via `_lib.paths.ensure_backend_src_on_path()`. Loaders that
  live in a dashed, non-package dir are imported via `_lib.paths.import_by_path`.
- **Secrets precedence (R2/R3).** `explicit CLI flag  >  tenant secrets.local.json  >  loud
  named error`. There is no third fallback: a missing required key fails, naming the key. See
  `scripts/tenants/README.md` for the named-credentials map.
- **Dry-run first (R5).** Every runner defaults to a dry-run that writes nothing; `--apply`
  performs writes. Runners are idempotent and never auto-target a tenant (`--tenant` is required
  with no default, except where the operation is tenant-global such as table provisioning).

## Adding a new module or tenant

- **New module** `M`: create `onboarding/M/_generic/` (runners) and `onboarding/M/<tenant>/`
  (committed config); reuse `_lib` unchanged.
- **New tenant** `T` for an existing module: add `onboarding/<module>/T/` (config) and
  `tenants/T/` (secrets). No change to the generic runners.
