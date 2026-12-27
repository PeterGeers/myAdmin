# Cognito (sub-area)

**Area:** `Common/` · **Index:** [`../README.md`](../README.md)

AWS Cognito identity for myAdmin: the audience pools, groups, triggers, and the
choice-based sign-in posture (**ADR 0012**).

## Active

| Spec | Status | What |
| --- | --- | --- |
| [PassKey](PassKey) | In progress | Passkey / WebAuthn implementation. Decision 1.1 ("disable MFA to enable passkeys") is **superseded-in-part** by ADR 0012. **Still open here:** Google federated login / identity linking (migration `identity_links`, prime-ID resolution, auto-link), a stale frontend-test block, and the custom-app-domain contingency. |

## Archived (`_archive/`)

| Spec / doc | Status | What |
| --- | --- | --- |
| [_archive/cognito-token-hardening](_archive/cognito-token-hardening) | Complete *(done)* | Pool A token hardening — refresh lifetime (A2/A3) + the choice-based factor posture (passkey preferred · email-OTP recovery · MFA `OFF`; borrowed-device + shared-device session). Shipped to production 2026-12-27 (PR #398 / #401). |
| [_archive/cognito-admin-pool-resolution](_archive/cognito-admin-pool-resolution) | Complete *(done)* | Admin / SysAdmin pool resolution bugfix (21/21 tasks). |
| `_archive/*.md` | Superseded docs | The initial pool build: `setup-guide`, `implementation-guide`, `user-pool-setup-guide`, `terraform-vs-implementation-guide`, `user-management-ui`, `hosted-ui-*`, `tasks.md`. Superseded by the specs above plus `docs/runbooks/pool-a-sign-in.md`. |

## Live references

- Sign-in posture, factors and recovery: `docs/runbooks/pool-a-sign-in.md` (ADR 0012).
- Pool A claims / audience: steering `21-identity.md`.
- Pool facts (ids, accounts, triggers): steering `23-aws-accounts.md` and `infrastructure/cognito.tf`.

## Note on `findings.md`

`.kiro/specs/**/findings.md` files are **gitignored scratchpads** (`.gitignore`) — not durable.
Anything worth keeping must be relocated into the spec docs: the passkey **F-002/F-003**
findings now live in `PassKey/tasks.md` (§1.4a) and `sam/pretokengen/DEPLOY.md`, and the
`infrastructure/cognito.tf` comments point there rather than at a findings file.
