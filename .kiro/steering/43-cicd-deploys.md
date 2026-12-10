---
inclusion: auto
---

# CI/CD — workflows, branch→env contract, promote-to-prod runbook

Facts: accounts/OIDC/pools → `23`; stacks → `35`; `APP_ENV` → `.kiro/specs/Common/test-environment/`.

## Branch → environment contract

The branch a commit lands on IS the env selector — merging to `main` deploys production.

| Branch | Env | `--config-env` (SAM) / `VITE_APP_ENV` |
| --- | --- | --- |
| `test` | TEST | `test` — stacks `test-sam-members`, `test-pretokengen` |
| `main` | PRODUCTION | `prod` — stacks `sam-members`, `pretokengen-prod`; `VITE_APP_ENV=production` |

Feature branches never deploy (only *push* to `test`/`main` or dispatch); CFN stacks are hyphenated
while tables keep `test_` — don't "fix" either.

## Branch protection is rulesets-as-code

Committed JSON per ruleset under `.github/rulesets/` answers "is `main` protected, and with what?".

| File (id) | Ref | Enforces |
| --- | --- | --- |
| `release-main.json` (28312126) | `refs/heads/main` | PR-only with **merge commits**; required `Analyze (python|javascript-typescript|actions)` + `GitGuardian Security Checks` |
| `release-test.json` (28312125) | `refs/heads/test` | PR-only (merge **or** squash); same CodeQL trio + GitGuardian |

Zero bypass actors; **0 required approvals** by decision (a solo maintainer cannot self-approve);
`require_extra_approval_for_unattributed_changes` **on** (a bot/AI commit needs a human). The "main
isn't protected" banner is a FALSE POSITIVE — do NOT add a classic rule; it forks the truth.

Drift check (owner-run; CI has no Administration token): `python3 scripts/check_branch_rulesets.py
[--strict | --offline]`; CI gates the COMMITTED config via `test_branch_ruleset_drift.py`
(`pr-gate.yml` + nightly). Change a ruleset in a reviewed PR, then OWNER-RUN the apply script.

> **Known gap:** on `main` only the security scans are required — no per-PR lint/test gate blocks a `test → main` merge (dropped `Backend Gate` 2026-12-02 for dispatch lag).

## Quality gates (no deploy)

**CURRENT STATE (2026-12-03):** `pr-gate.yml` ACTIVE (required on `test`); Backend/Frontend CI
`disabled_manually`; the nightly `full-test-suite.yml` is the AUTHORITATIVE run.

| Workflow | State | What it does |
| --- | --- | --- |
| `pr-gate.yml` (`Backend Gate`) | **ACTIVE** | Stdlib guards + offline ruleset drift + **SAM ruff lint (BLOCKING, 2026-12-04)** + `tests/api` + `tests/integration` (self-skips without a DB). PR→`main`/`test`, not path-filtered; required on `test`, advisory on `main`. |
| `backend-code-quality.yml` / `frontend-ci.yml` | **DISABLED** | ruff + vulture + py_compile + units / ESLint `--max-warnings=0` + vitest + build. |
| `full-test-suite.yml` | **ACTIVE — authoritative** | Full backend+SAM+frontend suites + artifacts; **SAM `ruff check` is BLOCKING** since 2026-12-04 (backlog drained 30 → 0) — here *and* per-PR via `pr-gate.yml`; every other lint/format report-only; nightly `37 1 * * *` + dispatch. |
| CodeQL + GitGuardian | ACTIVE | Code + secret scanning; green before merge. (`main-source-guard.yml` fails a PR into `main` whose head isn't `test`; advisory.) |

CodeQL is ADVANCED-SETUP (`.github/workflows/codeql.yml`: push/PR, weekly, dispatch); default setup
stays OFF. GitGuardian also runs locally (`ggshield`, `scan-secrets-local.sh`). A scoped bugfix needs
only its paired tests (`34`/`30`).

## Deploy workflows

| Workflow | Trigger (push paths) | Target |
| --- | --- | --- |
| `deploy-sam-members.yml` | `main`/`test`, `sam/members/**`, `sam/shared/**`, self | SAM Members stack, data acct `506221081911` |
| `deploy-sam-pretokengen.yml` | `main`/`test`, `sam/pretokengen/**`, `sam/shared/**`, self | PreTokenGen Lambda + layer |
| `deploy-frontend.yml` | `main`, `frontend/**`, `docs/**`, self | Production SPA + MkDocs → GitHub Pages |

All: `config-env` from the branch (dispatch defaults `test`), OIDC → `NonprofitDeployRole` (**no stored
secrets**), `concurrency`, per-env `samconfig.toml` params. **Deploys touch the DATA account only**; Pre-Token-Gen is an identity-account manual step (`sam/pretokengen/DEPLOY.md`).

## Infrastructure-as-Code (Terraform)

**No Terraform workflow exists** (SAM + frontend only); `infrastructure/*.tf` is applied manually,
plan-first. State/provider facts, the stateful-resource STOP rule and the deploy ordering live in
`infrastructure/README.md` → "Terraform apply runbook". Owner-run: `destroy`, `-replace=`, state surgery.

## Promote `test` → `main` (production)

1. **Confirm TEST is green & verified** live, not just units.
2. **Open ONE PR `test → main`**; close stale ones.
3. **Preview changesets** — SAM `sam deploy --config-env prod --no-execute-changeset`; Terraform
   `plan -out` if `.tf` changed; no `Replacement: True` on a stateful resource.
4. **Clear security gates** — CodeQL AND GitGuardian green; fix root cause, don't suppress.
5. **Merge with a MERGE COMMIT** (not squash) — the owner, or the agent only after the owner explicitly approves THIS PR (Non-negotiables).
6. **Watch the deploys**, then trust the CLI (`gh run list` lags): `aws cloudformation describe-stacks --stack-name sam-members --profile nonprofit-deploy --region eu-west-1 --query 'Stacks[0].[StackStatus]' --output text` → `UPDATE_COMPLETE` (test: `test-sam-members`).

## Non-negotiables

- **Never push straight to `main`**; every change lands in `test` first (PR) with the full suite +
  a live TEST check, then ONE `test → main` PR. Protection: `check_branch_rulesets.py` /
  `apply_branch_rulesets.sh`, never click-ops.
- **No AWS secrets in CI** (OIDC only); **branch decides the env**; **dispatch defaults `test`**;
  **a merge to `main` IS a production deploy**.
- **A `main` merge needs the owner's explicit, per-PR approval — then either side may execute it.**
  An agent opens the promotion PR, watches the gates and reports it ready; it may run
  `gh pr merge <n> --merge` ONLY when the owner has approved *that* PR (by number/title) in the
  conversation, **after** the gates are green. Approval is per-PR and never standing/blanket. Before
  merging the agent re-reads `gh pr checks`, confirms head=`test` / base=`main`, and posts the
  approval + gate evidence as a PR comment — GitHub still records the token holder as `merged_by`,
  and that comment is the audit trail. Never `--delete-branch` (it would delete `test`). No approval → the merge stays the owner's; merging into `test` stays allowed without it.
- **A stuck promote has ONE scripted escape hatch:** `release-main.json` `enforcement: "disabled"` →
  `apply_branch_rulesets.sh` → merge → restore `active` → `--strict` check. Treat the window as a
  production hazard.
- **A missing required check is usually a QUEUED run** (dispatch lags 5–15 min). **Terraform is manual + plan-first**; never commit `tfstate`; never hand-edit live infra.
