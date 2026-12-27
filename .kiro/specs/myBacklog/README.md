# myBacklog (area)

**Area:** `.kiro/specs/` · **Convention:** steering [`40-spec-workflow.md`](../../steering/40-spec-workflow.md)
§"Spec tree, areas and status"

Backlog candidates — *unstarted* work, one Markdown file per item. When an item is picked up it
**graduates into its own spec folder** and the candidate file is **removed** (steering `40`: active
specs live in the area; converted items leave the backlog). `git mv` is used where a candidate
becomes a spec, so history is preserved.

> **Reading a `myBacklog/<file>.md` reference in another spec.** Those lines record *provenance* —
> e.g. *"Origin: the backlog candidate `myBacklog/X.md` — graduated into this spec"*. Most such
> candidate files no longer exist **by design**: they were consumed. Only the files listed below are
> live; when in doubt run `ls .kiro/specs/myBacklog/`. (`.kiro/specs/**/findings.md` are a separate
> matter — gitignored scratchpads, never durable.)

## Live candidates

- `config-promotion-inconsistency-across-planes.md`
- `email-verification-service-error-leak.md`
- `google-drive-oauth-rotation.md`
- `media-asset-merge-breaks-direct-key-references.md`
- `members_labels_keys.md`
- `passkeys-registration-failure.md`
- `pitr-backup-dynamodb.md`
- `s3-object-management-sam.md`
- `sam-data-migration-framework.md`
- `sqs-analysis.md`
- `tenant-branding-logo-single-source.md`
- `001 sam-events-basic-principles.md`
- `001 plan of approach to migrate events` (extensionless)

## Archived

- [`_archive/`](_archive) — closed/consumed candidates, incl. `session-hardening.md` (the A/B/C
  session-hardening programme changelog, archived 2026-12-27 once its specs shipped).
