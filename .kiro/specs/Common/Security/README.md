# Common/Security — area index

> **Map only.** The rules — lifecycle states, document status vocabulary, task markers, archiving to
> `_archive/` — live in `.kiro/steering/40-spec-workflow.md` and the `#specs-reference` skill. This
> file just links what is in this area so nothing here is invisible.
>
> Standing architecture rules are **not** duplicated here: two-plane security model →
> `20-platform-architecture.md`; verified-JWT-only → `22-authentication.md`; accounts →
> `23-aws-accounts.md`; SAM tenancy (structural-only, no `LeadingKeys`) → `35` rule 5 / `23` §Tenant
> keys.

## Assessment & hardening runs (dated, newest first)

| Run | Scope | State |
| --- | --- | --- |
| [security-assessment-2026-12-08](security-assessment-2026-12-08/) | Full three-perspective assessment over **both planes**, seeded from live CodeQL (100 open: 14 high / 86 medium). Produced the typed-error migration, the SNS webhook auth fix, the STR payout tenant fix, and R16/R17. | **Complete** — 19/19 tasks, merged in PR #332 (merge commit `c08c3d19`); post-merge `test` = 33 open (28 high / 5 medium), `py/stack-trace-exposure` = 0 |
| [security-assessment-2026-10-19](security-assessment-2026-10-19/) | CodeQL-seeded assessment; established the 100-alert baseline and executed the `str(e)` error-contract sweep. | Executed — its `tasks.md` carries an appended execution record (including the honest CodeQL diff) |
| [security-assessment-2026-09-26](security-assessment-2026-09-26/) | Narrow, manual **OIDC deploy-role trust audit** (plus a scope that predates CodeQL seeding). | Run recorded |
| [security-hardening-2026-06-28](security-hardening-2026-06-28/) | Earlier hardening spec (requirements / design / tasks). | See its own `tasks.md` |

## Operational runbooks & reference

| Folder | What it is |
| --- | --- |
| [railway-breach-rotation](railway-breach-rotation/) | Credential-rotation runbook after the Railway breach (requirements / design / tasks). **Start here during an incident.** |
| [Role based access](Role%20based%20access/) | RBAC design + migration notes: module permissions, menu/reports wiring, role separation, user-management UI, quick reference. |

## Standing documents

- [SECURITY_QUICK_REFERENCE.md](SECURITY_QUICK_REFERENCE.md) — the one-page operator checklist.
- [Environment-Files-Strategy.md](Environment-Files-Strategy.md) — where env files live and what may be committed (ties to `41-shell-environment.md`).
- [GitGuardian-Integration.md](GitGuardian-Integration.md) · [GitGuardian-Status.md](GitGuardian-Status.md) · [GITGUARDIAN_CONFIG.md](GITGUARDIAN_CONFIG.md) — secret-scanning integration, current status, and configuration.
- [ENCRYPTION_KEY_STORAGE.md](ENCRYPTION_KEY_STORAGE.md) — **currently an empty file.** Known gap: the `CREDENTIALS_ENCRYPTION_KEY` storage plan (risk E4 in `security-assessment-2026-12-08`) has no written record here yet. Fill it or delete it — do not leave a link that promises content it does not have.

## Where new security work goes

- A **dated run** of `.kiro/specs/code-quality-maintenance/prompts/prompt-security.md` → its own
  `security-assessment-YYYY-MM-DD/` folder, with `.config.kiro`, `tasks.meta.json`, `requirements.md`
  and `tasks.md` (that prompt specifies the shape).
- A **one-off audit** (a trust boundary, a specific exploit) → its own named folder, like
  `security-assessment-2026-09-26/`.
- A **concrete fix with tests** that outgrows the assessment → graduate it into its domain area
  (`FIN/`, `Members/`, `Common/Serverless-applications/`) and link it back here.