# Phase 0 — the pre-deploy scope-vocabulary audit (task 1)

- **Why:** R7.1. The load-time validator (task 4) rejects a vocabulary whose values are not addressable
  or not collision-free; once it ships, a rejected value turns the tenant's scope READ into an error. So
  the vocabulary is audited in an environment **before** the validator reaches it. This file is the record
  of that audit.
- **Tool:** `scripts/audit_scope_slug_vocabulary.py` (read-only; imports the rule, never re-implements it).
- **Gate:** exit `0` = PASS, `1` = FAIL (blocking), `2` = could not run.

## Provenance

| Field | Value |
| --- | --- |
| Run at | 2026-12-06T22:17Z (UTC) |
| Account (data plane) | `506221081911` (`nonprofit-deploy`, steering 23) |
| Region | `eu-west-1` |
| TEST table | `test_governance_projection` |
| PROD table | `governance_projection` |
| Command | `GOVERNANCE_PROJECTION_TABLE=<env table> backend/.venv/bin/python scripts/audit_scope_slug_vocabulary.py --all --region eu-west-1 --profile nonprofit-deploy --json .agent-output/scope-slug-audit-<ENV>.json` |
| Raw JSON | `.agent-output/scope-slug-audit-TEST.json`, `.agent-output/scope-slug-audit-PROD.json` |

## Verdict

**PASS in both environments** — identical vocabulary, zero unaddressable values, zero canonical
(duplicate-spelling) groups, zero slug collisions.

## The audited vocabulary (h-dcn, `config#scope` → dimension `region` → field `region`, enabled)

| Declared value | `scope_canon` | `scope_slug` | Rendered mailbox |
| --- | --- | --- | --- |
| `Brabant/Zeeland` | `brabant zeeland` | `brabant-zeeland` | `secretaris.brabant-zeeland@h-dcn.nl` |
| `Duitsland` | `duitsland` | `duitsland` | `secretaris.duitsland@h-dcn.nl` |
| `Friesland` | `friesland` | `friesland` | `secretaris.friesland@h-dcn.nl` |
| `Geen` | `geen` | `geen` | `secretaris.geen@h-dcn.nl` |
| `Groningen/Drenthe` | `groningen drenthe` | `groningen-drenthe` | `secretaris.groningen-drenthe@h-dcn.nl` |
| `Limburg` | `limburg` | `limburg` | `secretaris.limburg@h-dcn.nl` |
| `Noord Holland` | `noord holland` | `noord-holland` | `secretaris.noord-holland@h-dcn.nl` |
| `Oost` | `oost` | `oost` | `secretaris.oost@h-dcn.nl` |
| `Utrecht` | `utrecht` | `utrecht` | `secretaris.utrecht@h-dcn.nl` |
| `Zuid Holland` | `zuid holland` | `zuid-holland` | `secretaris.zuid-holland@h-dcn.nl` |

Two of the ten match the rule doc's worked examples verbatim (`Groningen/Drenthe`, `Zuid Holland` in its
untrimmed form), so the shipped canon and the frozen rule agree on REAL data — not only on the table.

## Observations for the OWNER (not gate failures)

1. **`Geen` becomes a mailbox.** `Geen` (`no region`/`none`) is a declared region, so the rule derives
   `secretaris.geen@h-dcn.nl` and a template that addresses every region will mail it. Does that mailbox
   exist, and should a member whose region is `Geen` be mailed a regional address at all? Options:
   declare the value differently (if the mailbox is `secretaris@`), or exclude `Geen` from mail in the
   compose (an operation-model question, `myBacklog/mail-compose-capability-model.md`).
2. **`Duitsland`** is a declared region outside the Netherlands — presumably intentional (members abroad),
   but it means the regional-secretary convention must hold for it too.
3. **One tenant only.** Exactly one tenant (`h-dcn`) owns a `config#scope` row in either environment, so
   every multi-tenant statement in this spec stays theoretical today (no other tenant pays anything).

## Re-running

```bash
cd /home/peter/projects/myAdmin
GOVERNANCE_PROJECTION_TABLE=test_governance_projection \
  backend/.venv/bin/python scripts/audit_scope_slug_vocabulary.py \
  --all --region eu-west-1 --profile nonprofit-deploy \
  --json .agent-output/scope-slug-audit-TEST.json
```

Swap the table name for `governance_projection` to audit PROD (read-only). Task 12.4 re-runs PROD
immediately before promotion, because a vocabulary can change between now and then.
