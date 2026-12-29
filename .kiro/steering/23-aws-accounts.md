---
inclusion: auto
---

# AWS Accounts & Infrastructure — Platform Model

> Active-rules summary. Reasoning: `.kiro/specs/Common/Serverless-applications/multi-tenant/Analysis/`
> (`second_thoughts.md`, `migration_plan.md`, `environments_and_testing.md`). Decision of record: ADR
> 0003. Phase/status: `00-index.md`.

## Account model

The platform spans two AWS accounts plus Railway. The **settled target**: identity in the
`personal` account; all generic infrastructure + data in the `nonprofit` account; Railway/MySQL
untouched. **That target is only partly met today** — myAdmin's *own* generic services still sit in
`personal`, and closing that gap is roadmap **S6** ("Move myAdmin's AWS footprint to the nonprofit
account", `migration_plan.md`), still **⏳ not started** per `00-index.md`. Cognito is the one
**deliberate** cross-account exception that stays in `personal`.

> **Verified live 2026-12-29** (read-only). The split below is what is *actually deployed*, not the
> target. Re-verify with `aws s3api list-buckets` / `aws dynamodb list-tables` / `aws sns list-topics`
> / `aws cognito-idp list-user-pools --max-results 60` / `aws route53 list-hosted-zones`, run against
> both `--profile personal` and `--profile nonprofit-deploy` (the deploy role cannot list
> Route53/Secrets in nonprofit — expect `AccessDenied` there).

- **Identity account (personal, `344561557829`)** — profile `personal`. Tenant-neutral. Holds identity
  **and** (until S6) myAdmin's legacy generic services — it is **not** identity-only today.
  - **Cognito pools (the identity layer):**
    - **Pool A (admins):** the existing pool **named `myAdmin`** — id `eu-west-1_Hdp40eWmu`, app client
      `myAdmin-client` (`66tp0087h9tfbstggonnu5aghp`), Plus tier, PRODUCTION, kept in place. ("Pool A" is
      the audience label; `myAdmin` is its name.)
    - **Pool B (end-users):** a NEW Essentials pool — deferred (`00-index.md`), addable config-only via
      the S2 issuer registry.
    - **Standing test pool `myAdmin-test`** — id `eu-west-1_xyrlzfqbl`, client `myAdmin-test-client`
      (`43s15cm8qcgg8an85udt0e087u`): Essentials; mirrors Pool A's client config/claim shapes/groups;
      **no Pre-Token-Generation trigger** (Pool A's `LambdaConfig` is empty). Seeded with throwaway
      users (one per role/claim shape + an empty-groups case). **All identity work is validated here
      first**; Pool A changes only after gated validation. Permanent (10k MAU free).
      `iss` / `jwks_uri`: `https://cognito-idp.eu-west-1.amazonaws.com/eu-west-1_xyrlzfqbl[/.well-known/jwks.json]`.
  - **myAdmin generic services still here — the S6 backlog** (authored by `infrastructure/*.tf`, whose
    Terraform state bucket is `myadmin-terraform-state-eu-west-1`): **S3** `myadmin-shared-production`;
    **DynamoDB** `myadmin-landing-pages`, `Parameters`; **SNS** `myadmin-notifications`,
    `myAdmin-notifications`, `myadmin-ses-delivery`, `news`; **Route53** hosted zone `jabaki.nl`; one
    **CloudFront** distribution. (Also holds app-shaped legacy tables `Members`/`Events`/`Orders`/… that
    predate the nonprofit deployment.)
- **Infrastructure & data account (nonprofit, `506221081911`)** — profile `nonprofit-deploy`. No pool
  of record (Cognito triggers attach cross-account). Holds the **module/data plane** and the **H-DCN
  app**:
  - **DynamoDB:** `governance_projection` (+ `test_`), `sam-members` (+ `test_`), `Counters`,
    `StockMovements`, and the H-DCN per-app tables `Members`/`Events`/`Orders`/`Payments`/`Producten`/
    `Memberships`/`Carts` (+ `-Test`).
  - **S3:** the `myadmin-*` nonprofit buckets (`myadmin-shared`, `myadmin-shared-test`,
    `myadmin-shared-backup-20261128`, `myadmin-public-pages-nonprofit-506221081911`,
    `myadmin-tfstate-nonprofit-506221081911`) **and** all `h-dcn-*` buckets (`h-dcn-data-506221081911`,
    reports, templates, frontends, dynamodb-imports).
  - **SNS** `members-mail-feedback` (+ `test_`); **CloudFront** `portal.h-dcn.nl`,
    `testportal.h-dcn.nl`, `*.jabaki.nl`; **Cognito** the H-DCN pool `eu-west-1_fcUkvwjH5`; plus the
    `sam-*` API Gateway/Lambda.
- **Railway (external)** — the Flask backend + MySQL; stays as-is and is the tenant system of record.
  Only its AWS resources move to nonprofit (roadmap S6, `migration_plan.md`).

## Cognito pool inventory (current)

- **Active — keep:** `eu-west-1_Hdp40eWmu` (`myAdmin`, prod Pool A); `eu-west-1_xyrlzfqbl`
  (`myAdmin-test`, standing test pool); `eu-west-1_fcUkvwjH5` (nonprofit H-DCN) — **must be kept while
  h-dcn runs**; decommission it only when h-dcn is retired.
- **Decommissioned (already deleted):** `eu-west-1_OAT3oPCIm`, `eu-west-1_VtKQHhXGN`.

## Quick access & credentials

```bash
# MUST print 506221081911 (not the personal 344561557829):
env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN \
  aws sts get-caller-identity --profile nonprofit-deploy --region eu-west-1 --output json
```

The committed `.env` files are NOT a credential source (since the 2026-10-12 `load_dotenv` bugfix):
static keys were removed; credentials resolve from `~/.aws` profiles / Railway service variables. The
**override-ranking trap** (static env keys rank ABOVE `AWS_PROFILE`) and the `env -u ...` strip are
fully documented in `41-shell-environment.md` → "AWS accounts & credentials" — load that before any
identity-sensitive command. A wrong account surfaces as `ResourceNotFoundException` on
`sam-members` / `governance_projection`.

## Guardrails

- Region: `eu-west-1` throughout.
- DynamoDB tables, Cognito pools and S3 data buckets are managed **outside** CloudFormation (or with
  `DeletionPolicy: Retain`) — a prior deploy deleted prod data by not doing this.
- Never `--delete` / `rm --recursive` against a data bucket; back up before a data move; keep distinct
  data buckets separate.
- Critical env vars fail fast (throw on missing) — no dangerous fallbacks. DynamoDB is
  `PAY_PER_REQUEST`.
- **SAM-module table naming:** module tables carry a `sam-` name to avoid colliding with legacy per-app
  tables (`Members`, `Events`, `Carts`, `Counters`, `Payments`, `Memberships`, `Orders`, `Producten`,
  `StockMovements`, …), which keep their names untouched. **PROD tables are unprefixed
  (`sam-members`, `governance_projection`); non-prod uses a `test_` PREFIX.** Names resolve from a
  per-module env var (fail-fast), never hardcoded; `samconfig.toml` pins them (`35` rule 6).
  **Isolation = per-stack exact-ARN IAM + distinct stack names, NOT a name wildcard:** each stack's role
  may only reach the EXACT table ARN its parameters resolve to (`table/test_sam-members` vs
  `table/sam-members`), stronger than a wildcard. This is the **only** IAM-level isolation:
  `tenant_id` `LeadingKeys` is **not** deployed (see §Tenant keys), so *which partition* a call may
  touch is enforced by the repository in code, not by IAM. CFN stack names are hyphenated
  (`test-sam-members`) while the table keeps `test_`.
  *Historical note (do not restore):* the earlier `-test` suffix / `table/sam-*` wildcard policy was
  never deployed; do not rename live `test_` tables to chase it.
- **Pool deletion is high-risk and irreversible** — manual only, never from automation, and only after
  confirming no dependency.
- **`cognito-idp update-user-pool` REPLACES the WHOLE pool config** — never call it with a partial
  config: it overwrites every block, and omitting `--lambda-config` BLANKS the Pre-Token-Generation
  trigger (`pretokengen-prod`), stripping `custom:entitlements` from every token (platform-wide auth
  breakage). The trigger lives outside Terraform/CFN (`sam/pretokengen` + a manual identity-account
  attach), so nothing re-adds it silently. Before calling: READ the current config and PASS BACK
  UNCHANGED every block you are not editing; verify the trigger survived. Prefer the NARROW APIs
  (`set-user-pool-mfa-config` touches only MFA/WebAuthn). Bit once (2026-10-07) — see
  `sam/pretokengen/DEPLOY.md` ("update-user-pool is picky: include settings that must
  persist"); codified in
  `null_resource.cognito_passkey_post_apply` + `lifecycle.ignore_changes` in `infrastructure/cognito.tf`.

## Tenant keys (per plane)

- **Flask/MySQL:** the `administration` column; scope every query by it (`31`).
- **SAM/DynamoDB:** `tenant_id` partition key, pinned in the repository layer for every read/write.
  **There is NO `dynamodb:LeadingKeys` backstop deployed** — the module Lambda runs as one shared
  principal, and the plan (`sam/members/repository/table_design.py:254
  LEADING_KEYS_IAM_POLICY_PLAN`) needs per-request session tagging to be enforceable. Isolation is
  therefore **structural**: the repository + `test_members_repository_tenant_invariant.py` +
  `test_handler_repository_boundary.py` are the controls. See `35` rule 5; decision recorded in
  `.kiro/specs/Common/Security/security-assessment-2026-12-08/` (task 5).
