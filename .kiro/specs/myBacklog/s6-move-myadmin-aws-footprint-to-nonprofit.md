# SPEC CANDIDATE: S6 — move myAdmin's AWS footprint to the nonprofit account

**Status:** BACKLOG — plan of approach (governed by roadmap **S6**). **Not started.** The detailed
plan already exists at `.kiro/specs/Common/Serverless-applications/multi-tenant/Analysis/migration_plan.md`
(its Gate 1 → Phase 5 = S6; Phase 6 = S10).

**One line:** relocate myAdmin's *own* generic AWS services (**S3 / DynamoDB / SNS** + the
landing-page function) from the **personal** account (`344561557829`) into the **nonprofit** account
(`506221081911`), then repoint Railway's env vars. **Cognito does not move** (deliberate
cross-account identity exception). Railway/MySQL stay put.

**Why this candidate exists:** steering `23-aws-accounts.md` describes the *target* model ("identity
in `personal`; all generic infra + data in `nonprofit`") as if it were current, but the move is only
**partly** done. This tracks exactly what remains.

## Verified current split (read-only, 2026-12-29)

```bash
env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN \
  aws <svc> --profile <personal|nonprofit-deploy> --region eu-west-1 --no-cli-pager
```

### Still in the PERSONAL account — **the S6 backlog**

| Service | Resource | Where it's defined |
| --- | --- | --- |
| S3 | `myadmin-shared-production` | `infrastructure/s3.tf` (`myadmin-shared-${env}`) |
| DynamoDB | `myadmin-landing-pages` | `infrastructure/landing-pages.tf` |
| DynamoDB | `Parameters` | (myAdmin params table) |
| SNS | `myadmin-notifications`, `myAdmin-notifications`, `myadmin-ses-delivery`, `news` | `infrastructure/notifications.tf`, `ses.tf` |
| TF state | `myadmin-terraform-state-eu-west-1` | `infrastructure/main.tf` |
| Route53 | `jabaki.nl` (×2 hosted zones) | — |
| CloudFront | 1 distribution | — |

> `infrastructure/*.tf` (Terraform, state bucket in this account) is what deploys these — i.e.
> myAdmin's platform infra is currently **authored for the personal account**.

### Already in the NONPROFIT account

- **Module plane:** `sam-members` (+ `test_`), `governance_projection` (+ `test_`), SNS
  `members-mail-feedback` (+ `test_`), the `sam-*` API Gateway/Lambda.
- **Partial myAdmin footprint already created here:** `myadmin-shared`, `myadmin-shared-test`,
  `myadmin-shared-backup-20261128`, `myadmin-public-pages-nonprofit-506221081911`,
  `myadmin-tfstate-nonprofit-506221081911`.
- **H-DCN app:** Cognito `eu-west-1_fcUkvwjH5`; all `h-dcn-*` buckets; per-app tables
  (`Members`/`Events`/`Orders`/`Payments`/`Producten`/`Memberships`/`Carts` + `-Test`); CloudFront
  `portal.h-dcn.nl` / `testportal.h-dcn.nl` / `*.jabaki.nl`.

### Deliberately does NOT move

- **Cognito** — Pool A `eu-west-1_Hdp40eWmu` (+ test pool `eu-west-1_xyrlzfqbl`) stays in the
  identity (`personal`) account; no user/password/passkey migration (`migration_plan.md` Phase 4).
- **Railway / MySQL** — stay put; only their AWS endpoints repoint.

## Open questions to resolve in the spec

- **Which shared bucket is live?** `myadmin-shared-production` (personal, per TF) vs `myadmin-shared`
  (nonprofit). Confirm what prod actually reads (`S3_SHARED_BUCKET` in Railway).
- **Is the personal footprint still serving prod or vestigial?** e.g. the legacy app-shaped tables
  (`Members`/`Events`/…) in personal — confirm unused before any decommission (that's S10).
- **Landing pages (the roadmap "EXTRA"):** the function reads/writes the **personal**
  `myadmin-landing-pages` DynamoDB, while its static HTML is served from the **nonprofit**
  `myadmin-public-pages-nonprofit-506221081911` bucket via CloudFront. Reconcile both.

## What the spec (once started) must do

1. **Inventory + confirm** every resource above (Gate 1 in `migration_plan.md`).
2. **Recreate** SNS/S3/DynamoDB in nonprofit; **copy data** (copy → verify; no `--delete`).
3. **Repoint Railway** `.env` (`SNS_TOPIC_ARN`, `S3_SHARED_BUCKET`, `AWS_REGION`, nonprofit role);
   Cognito vars unchanged. Smoke-test login + S3 + SNS + a DynamoDB-backed feature.
4. **Governance:** update steering `23`/`41`/`11` once done; close roadmap **S6**.

## Relates to

- Roadmap **S6** (`.../multi-tenant/Analysis/overall_roadmap.md`) + `migration_plan.md` (the plan).
- Steering `23-aws-accounts.md`, `41-shell-environment.md`, `11-tech-stack.md` (now record the split).
- `infrastructure/*.tf` (defines the personal footprint) + `infrastructure/nonprofit-public-pages/`.
