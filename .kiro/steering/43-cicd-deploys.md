Yes
inclusion: auto
---

# CI/CD — workflows, branch→env contract, promote-to-prod runbook

How myAdmin's code reaches each environment. `.github/workflows/` holds two kinds of
workflow: **quality gates** (lint/test) and **deploy** (push to a live env). This file
owns the *process*; it does not restate facts other files own:

- Accounts, OIDC role, Cognito pools → `23-aws-accounts.md`.
- Per-env stack names / `samconfig.toml` deploy rule → `35-sam-module-architecture-sam.md`.
- `APP_ENV` / `VITE_APP_ENV` selection model → `.kiro/specs/Common/test-environment/` (Req 23).

## Branch → environment contract

The branch a commit lands on *is* the env selector — merging to `main` deploys production.

| Branch | Env | `--config-env` (SAM) / `VITE_APP_ENV` |
| --- | --- | --- |
| `test` | TEST | `test` — stacks `test-sam-members`, `test-pretokengen` |
| `main` | PRODUCTION | `prod` — stacks `sam-members`, `pretokengen-prod`; `VITE_APP_ENV=production` |

Feature branches (`spec/...`) never deploy — a deploy fires only on *push* to `test`/`main`
(or explicit `workflow_dispatch`). A feature-branch PR runs only the currently-enabled
gates (today: CodeQL + GitGuardian). CI mapping is separate from app source (Req 23.5).

> **CFN stack names can't contain underscores:** the CloudFormation stack is hyphenated
> (`test-sam-members`) while DynamoDB tables / env prefix keep the underscore
> (`test_sam-members`, `test_`). Intentionally different namespaces — don't "fix" either.

## Branch protection is rulesets-as-code (committed config)

`main` and `test` are protected by **repository rulesets**, not classic branch
protection. Every ruleset is committed under `.github/rulesets/` (one JSON file per live
ruleset), so "is `main` actually protected, and with what?" is answered by the repo, not
by a settings screen.

| File (ruleset id) | Ref | Enforces |
| --- | --- | --- |
| `protect-main-baseline.json` (24660088) | `~DEFAULT_BRANCH` | no deletion, no force-push (defence-in-depth behind `release-main`) |
| `release-main.json` (28312126) | `refs/heads/main` | no deletion / force-push; PR-only with **merge commits**; required checks `Analyze (python)`, `Analyze (javascript-typescript)`, `Analyze (actions)`, `GitGuardian Security Checks` (the source guard runs but is **not** required — see below) |
| `release-test.json` (28312125) | `refs/heads/test` | no deletion / force-push; PR-only (merge **or** squash); required checks the same CodeQL trio + `GitGuardian Security Checks` |

All three have **zero bypass actors** — an admin cannot force-push `main` either.
`required_approving_review_count` is **0 by decision** (a solo maintainer cannot approve
their own PR), while `require_extra_approval_for_unattributed_changes` is **on**: a
bot/AI-authored commit needs an extra human approval.

**The "Your main branch isn't protected" banner is a FALSE POSITIVE.** GitHub renders that
card from the *classic* protection object (`GET /branches/main/protection` → 404;
`branches/main.protection.enabled: false`), while the rulesets are active —
`GET /rules/branches/main` returns the full rule set and `branches/main.protected` is
`true`. **Do NOT add a classic protection rule to silence it:** that creates a second
source of truth, and classic rules cannot express merge-commit-only or the
unattributed-change approval. Record it here instead.

**Check for drift (owner-run):**

```bash
python3 scripts/check_branch_rulesets.py             # committed vs LIVE (warns if unreadable)
python3 scripts/check_branch_rulesets.py --strict    # unreadable live config fails too
python3 scripts/check_branch_rulesets.py --offline   # structural checks, no network
```

**Change a ruleset:** edit the JSON in a reviewed PR, then apply it — OWNER-RUN, because it
changes the guard-rails on a production deploy branch (same model as `terraform apply`):

```bash
scripts/apply_branch_rulesets.sh --dry-run     # print the PUT payloads, change nothing
scripts/apply_branch_rulesets.sh               # PUT + verify (asks for confirmation)
```

Never click-ops a ruleset change — GitHub would silently diverge from the committed file.
CI cannot read rulesets (the `Administration` permission is not grantable to a workflow
`GITHUB_TOKEN`, and this repo keeps no admin credentials in CI), so the live comparison is
the owner-run command above; CI gates the committed config *structurally* via
`backend/tests/unit/test_branch_ruleset_drift.py` — as a step in `pr-gate.yml`
("Backend Gate") on every PR into `main`/`test` since 2026-12-03, plus the nightly Full
Test Suite (a ruleset edit whose matching test change was forgotten used to surface only
at 02:00 the next night).

> **Known gap (unchanged by this config):** on `main` the required checks above are the
> security scans only, so no per-PR lint/test gate blocks a `test → main` merge — Backend CI
> and Frontend CI are `disabled_manually` and `full-test-suite.yml` is nightly. `pr-gate.yml`
> ("Backend Gate") IS ACTIVE and required on `test`, but `release-main.json` dropped that
> context on 2026-12-02 so a promote never waits on PR-dispatch. Closing the gap on `main`
> means re-adding that context (accepting the dispatch lag) or re-enabling those CIs.

## Quality gates (no deploy)

> **CURRENT STATE (`gh workflow list --all`, 2026-12-03): `pr-gate.yml` ("PR Gate") is
> ACTIVE** and its `Backend Gate` job is a required check on `test`. **Backend CI and
> Frontend CI are `disabled_manually`** — their YAML is still committed but GitHub does not
> run them on push or PR. So the per-PR checks today are **CodeQL x3 + GitGuardian +
> `Backend Gate` (on `test` only)**, and the authoritative full run is the nightly
> **`full-test-suite.yml`**. Frontend CI stays disabled until its `--max-warnings=0` ESLint
> backlog is cleared/scoped, or it goes red immediately.

| Workflow | State | What it does (trigger when enabled) |
| --- | --- | --- |
| `pr-gate.yml` ("PR Gate" → job `Backend Gate`) | **ACTIVE** | Stdlib guards + offline ruleset-drift check + `backend/tests/api` + `backend/tests/integration` (self-skips without a DB). PR→`main`/`test`, deliberately NOT path-filtered (a required check must always report). Required on `test`; advisory on `main` since 2026-12-02. |
| `backend-code-quality.yml` ("Backend CI") | **DISABLED** | ruff lint+format, vulture, py_compile, unit tests. PR→`main` paths `backend/**`. |
| `frontend-ci.yml` ("Frontend CI") | **DISABLED** | ESLint `--max-warnings=0`, vitest (`continue-on-error`), build. PR→`main` paths `frontend/**`. |
| `full-test-suite.yml` ("Full Test Suite") | **ACTIVE — authoritative full run (nightly)** | Full backend+SAM+frontend suites + artifacts (SAM/frontend lint report-only). Nightly cron `37 1 * * *` + dispatch (scope: all/backend/sam/frontend). |
| CodeQL + GitGuardian | ACTIVE (per-PR security gates) | Code scanning + secret scanning. Must be green on a PR before merge. |
| `main-source-guard.yml` ("Main Source Guard") | ACTIVE | Fails any PR into `main` whose head is not `test`. Runs on every promotion PR but is **not** a required check since 2026-12-02 (dropped with `Backend Gate` so a release does not wait on PR-dispatch lag) — a red guard is advisory: read it and re-open the PR from `test`. |

**CodeQL** is an ADVANCED-SETUP workflow committed at `.github/workflows/codeql.yml`
(`name: "CodeQL Advanced"`). It triggers on push + pull_request to `main` AND `test`, on a
weekly schedule, and on **`workflow_dispatch`** — so it gates PRs into `test` and `main`, and can
be run manually. It REPLACED GitHub's old default-setup CodeQL (the non-dispatchable
`event: dynamic` scan); default setup must stay OFF in Settings → Security → Code scanning or
the two conflict. Languages: python, javascript-typescript, actions.

**GitGuardian** (secret scanning) is separate and enforced LOCALLY by the git hooks (pre-commit
`ggshield` + pre-push `scripts/scan-secrets-local.sh`); the `GitGuardian Security Checks` entry
on a PR is the GitGuardian App mirroring that.

Trigger CodeQL manually:

```bash
gh workflow run "CodeQL Advanced" --ref <branch>     # e.g. --ref test
gh run list --workflow "CodeQL Advanced" --limit 5   # watch it
```

Check a commit's PR gate results (CodeQL + GitGuardian):

```bash
# <sha> = the commit to inspect (for a PR, its head commit):
SHA=$(gh pr view <PR> --json headRefOid --jq .headRefOid)   # or: git rev-parse origin/test
gh api repos/PeterGeers/myAdmin/commits/$SHA/check-runs
```

> **Bugfix scope note:** a full-suite run is not always warranted. For a scoped bugfix prefer
> the paired tests for changed files (change-with-tests contract, `34-backend-testing.md` /
> `30-backend-api-flask-mysql.md`); dispatch `full-test-suite.yml` (optionally a narrowed
> `scope:`) only when blast radius or cadence makes it relevant.

## Deploy workflows

| Workflow | Trigger (push paths) | Target |
| --- | --- | --- |
| `deploy-sam-members.yml` | `main`/`test`, `sam/members/**`, `sam/shared/**`, self | SAM Members stack, data acct `506221081911` |
| `deploy-sam-pretokengen.yml` | `main`/`test`, `sam/pretokengen/**`, `sam/shared/**`, self | PreTokenGen Lambda+layer, data acct `506221081911` |
| `deploy-frontend.yml` | `main`, `frontend/**`, `docs/**`, self | Production SPA + MkDocs → GitHub Pages |

All deploy workflows: resolve `config-env` from the branch (`test`→`test`, else `prod`;
`workflow_dispatch` **defaults `test`**); auth via **short-lived GitHub OIDC** assuming
`arn:aws:iam::506221081911:role/NonprofitDeployRole` (**no stored AWS secrets**); carry a
`concurrency` group; read per-env params from `samconfig.toml [<config-env>]` so CI and a
manual `sam deploy --config-env <env>` produce the same stack.

**Frontend TEST has no hosted target yet:** `deploy-frontend.yml` publishes only the `main`
(production) build to the single Pages site. The TEST frontend is the local dev server
(`VITE_APP_ENV=test`, `localhost:3000`). Add a `test`-branch job when a hosted TEST target exists.

**Deploys touch the DATA account only** (`506221081911`): Lambda, layer, same-account IAM,
and the cross-account invoke *permission*. Attaching the Pre-Token-Generation **trigger** on
the Cognito pool is in the identity account (`344561557829`) and is a **separate manual step**
(`sam/pretokengen/DEPLOY.md`). A merge never (re)wires the pool.

## Infrastructure-as-Code (Terraform) — NOT in the pipeline (yet)

> **CURRENT STATE: there is NO Terraform workflow.** `.github/workflows/` has no
> `terraform plan`/`apply` step — the deploy workflows above are SAM + frontend only. The
> `infrastructure/*.tf` (CloudFront, Cognito, SNS, S3, IAM, the application-form
> `frame-ancestors` KVS + function) is applied **manually from a workstation** per
> `infrastructure/README.md`. So "codified deploy, not hand-typed" (below) is TRUE for
> SAM/frontend but ASPIRATIONAL for Terraform — a `.tf` header that says "deployment is
> codified (steering 43)" means *will be*; today a human runs the apply. Close this gap by
> adding a `deploy-infra.yml` (OIDC → `NonprofitDeployRole`, `plan` on PR / `apply` on
> `main`) rather than by hand-applying more often.

**State + provider (facts, `infrastructure/main.tf`):** remote **S3 backend**
`myadmin-terraform-state-eu-west-1`, key `infrastructure/terraform.tfstate`, region
`eu-west-1`; AWS provider `~> 5.0`; a committed `.terraform.lock.hcl`. The S3 backend — not
any local file — is the source of truth. **Never commit `terraform.tfstate*`**: local state
files in the working tree are stale scratch, not authoritative; `.gitignore` them and read
state from the backend (`terraform state list`).

**Target account:** Terraform manages the DATA account `506221081911` (CloudFront, KVS, IAM)
plus identity-account Cognito — see `23-aws-accounts.md`. Sanity-check `aws sts
get-caller-identity` before an apply; the override-ranking trap (`41-shell-environment.md`)
can silently point you at the wrong account.

**Manual apply workflow (until a pipeline exists):**

1. **`terraform init`** (first run / after a provider or backend change; `-upgrade` to move
   within the pinned range).
2. **`terraform plan -out=tf.plan`** — ALWAYS plan to a saved file and READ it. Scope a
   focused change with `-target` (e.g. `-target=aws_cloudfront_function.application_form_frame_ancestors`)
   to shrink blast radius, but a `-target` run is a patch, not a reconcile — follow it with a
   full untargeted `plan` to confirm no drift.
3. **Inspect for danger BEFORE applying** — a destroy or a `# forces replacement` on a
   STATEFUL / shared resource (the `public_pages` CloudFront distribution, a KVS, a Cognito
   pool, an S3 bucket) is a STOP: replacing a live distribution or pool is a user-visible
   outage. Confirm the plan only *adds/updates in place* for such resources.
4. **`terraform apply tf.plan`** — apply the exact reviewed plan (never a bare
   `terraform apply` that re-plans and prompts `yes` against unseen changes).
5. **Record** what was applied (the plan summary) alongside the PR that merged the `.tf`, so
   the manual apply is traceable to a reviewed change.

**Change-with-review:** commit the `.tf` edit through the SAME reviewed PR as the code that
depends on it (the builder's embed feature needs the `frame-ancestors` KVS/function), so the
infra change is reviewed even though its apply is manual. Never hand-edit live infrastructure
in the console to match code — the console drifts from state; change the `.tf` and apply.

**Ordering with SAM/frontend:** when an IaC change is a PREREQUISITE for a code deploy (the
`frame-ancestors` function reads the KVS the backend populates from
`application_embed_origins`), apply the Terraform FIRST (or in the same window), then let the
codified SAM/frontend deploy follow — otherwise the feature is half-wired (a tenant authors
origins nothing enforces). Note the two live in different lifecycles (Terraform state vs.
CloudFormation stacks) and must not reference each other's resources by hard-coded id.

**Destroy / high-blast-radius ops** (`terraform destroy`, `-replace=`, `state rm`/`import`,
a backend migration) are owner-run only, never agent-run, and never without a reviewed plan.


## Promote `test` → `main` (production) runbook

1. **Confirm TEST is green & verified** — gates pass on `test`; exercised in live TEST, not just units.
2. **Open ONE PR `test → main`** for the whole promotion; close stale ones.
3. **Preview prod changesets** — for SAM, `sam deploy --config-env prod --no-execute-changeset`;
   confirm no unexpected `Replacement: True` on stateful resources.
3a. **Preview IaC changesets too** — if the promotion includes `infrastructure/*.tf`,
    `terraform plan -out=tf.plan` and confirm no `# forces replacement` on a stateful/shared
    resource; the manual `apply` happens in the same release window as the merge, not after.

4. **Clear security gates** — CodeQL **and** GitGuardian green on the PR; fix root cause, don't suppress.
5. **Merge with a MERGE COMMIT** (not squash) to preserve phase history on `main`. **OWNER-RUN:** an
   agent session STOPS here and reports the PR ready (see Non-negotiables) — this click is the last
   human gate before production.
6. **Watch the deploys** — the merge fires each deploy workflow whose paths changed (up to three
   runs, same title ≠ duplicate). Confirm each `success`, then verify the stack with the AWS CLI.
   **The CLI is authoritative — `gh run list` lags by minutes and makes a finished deploy look
   like one that never fired:**

   ```
   aws cloudformation describe-stacks --stack-name sam-members \
     --profile nonprofit-deploy --region eu-west-1 \
     --query 'Stacks[0].[StackName,StackStatus,LastUpdatedTime]' --output text
   ```

   must read `UPDATE_COMPLETE` (test env: `--stack-name test-sam-members`).

## Non-negotiables

- **Never push straight to `main`** — production goes through a reviewed PR.
- **Every change lands in `test` first (PR)**, passes the full test suite + manual test on TEST, then ships via ONE `test -> main` PR. The protection that enforces this is COMMITTED at `.github/rulesets/` (PR-only + required checks: CodeQL x3 + GitGuardian on BOTH branches; `test` additionally requires
  `Backend Gate` — the fast pre-merge gate — while `main` deliberately does NOT, because every
  commit on `main` arrived via `test` where it already ran) — verify with `python3 scripts/check_branch_rulesets.py`, change it with `scripts/apply_branch_rulesets.sh`, never by click-ops.
- **No AWS secrets in CI** — OIDC + `NonprofitDeployRole` only.
- **Branch decides the env** — resolve from `github.ref`, never hard-code `prod`/`test`.
- **`workflow_dispatch` defaults to `test`** — a mis-click must never deploy production.
- **A merge to `main` IS a production deploy** — treat every `test → main` merge as a release.
- **The `main` MERGE IS OWNER-RUN — an agent session stops at "ready to merge".** Because the merge
  above IS the release, a Cline/Kiro/automation session may open the promotion PR, watch the gates
  go green and REPORT it as ready — it must **not** run `gh pr merge <n>` (or click Merge) for a PR
  whose base is `main`. Stop at: PR open + `mergeable` / `mergeStateStatus = CLEAN` + every required
  check green + the Full Test Suite on `test` green, then hand over; the owner performs the merge
  from the GitHub UI or their own terminal. Rationale: the ruleset cannot distinguish a human
  decision from an agent action — GitHub records the identity that holds the token (`merged_by`), so
  an agent merge is INDISTINGUISHABLE from the owner's and ships to production unreviewed. Same
  model as `terraform apply` and `scripts/apply_branch_rulesets.sh` (owner-run, never click-ops).
  **Scope:** PRs targeting `main` only — merging into `test` stays allowed for an agent session,
  because `test` is not a deploy and its gate (`Backend Gate`) is the per-PR check.
- **A stuck promote has exactly ONE escape hatch — and it must be scripted.** A personal repo has no
  `User`/`Role`/`Team` bypass-actor type (`bypass_actors` with `actor_type: "User"` → HTTP 422) and
  `enforcement: "evaluate"` is also rejected with HTTP 422 on this plan. So a required check that
  cannot be produced leaves `main` unmergeable by *any* route. The documented recovery is
  `.github/rulesets/release-main.json` with `enforcement: "disabled"` → `scripts/apply_branch_rulesets.sh`
  → merge with a MERGE COMMIT → restore `active` and re-run
  `python3 scripts/check_branch_rulesets.py --strict`. Treat the window as a production hazard
  (verified 2026-12-02, ~40s), never leave it open.
- **A missing required check is usually a QUEUED run, not a broken config.** GitHub's
  `pull_request` dispatch on this repo has been observed 5–15 minutes late, so an empty
  `gh run list --event pull_request` proves nothing. Before concluding a ruleset is unsatisfiable,
  look for `queued` entries and re-read the PR's checks a few minutes later. (2026-12-02: a promote
  was merged ahead of its `Backend Gate` / `Main Source Guard` runs for exactly this reason —
  both went green minutes later.)
- **Terraform is manual + plan-first** — no pipeline today; `plan -out` → review for
  replacement/destroy on stateful resources → `apply` the saved plan. Never commit
  `tfstate`; never hand-edit live infra; destroy/`-replace`/state surgery is owner-run only.
