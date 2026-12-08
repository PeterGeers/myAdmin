# Members 51 — years-member rejoin support

## Status: In Progress — Phase 7 verified; PR #310 green (release gate pending)

Phases 1–6 are complete; Phase 7's CI/CD surface is verified:
- **PR #310 is green** — CodeQL ×3 + aggregator, GitGuardian, and Backend Gate all pass;
- full SAM suite green (4 skipped) and canonical SAM ruff clean locally;
- full frontend suite **4726 passed / 12 skipped** (385 files) locally;
- codified `deploy-sam-members` / `deploy-frontend` paths verified; no new plumbing needed.

The draft PR remains open until the remaining work is done: **7.4 production promotion**
(`test`→`main`, requires TEST access), then Phases 8–9 (no-migration round-trip and completion).

## Summary

`membership.years_member` (tenure) must survive a leave → rejoin. Prior tenure cannot be re-derived
after `joined_date` is replaced, so the platform stores **one admin-entered non-negative integer**:

```
membership.previous_years   (fixed, optional, default 0, no history)
years_member = previous_years + (reference.year - joined_date.year)   (calculated, read-only)
```

- **Fixed field** — new `previous_years` in `MEMBERSHIP_FIELDS`, group `membership`, order 41,
  string (canonical decimal), validated as a non-negative integer.
- **Derivation** — unchanged pure function; registry inputs gain `membership.previous_years`;
  closed periods still freeze at `leaving_date` when present.
- **Write path** — the administrator can set or change `previous_years` at any time through the
  member CRUD (create + edit); absent means `0`; public application and self-service cannot set it.
- **Boundaries** — it rides the existing member item; no migration, table, index, or route change.
- **All planes** — admin UI field + EN/NL labels, resolved-config baselines, classification row,
  paired backend/frontend tests, docs, CI/CD verification.

## Reading order

1. `requirements.md` — R1–R12 (behavior, AVG/GDPR minimisation, field model, write path, read
   path, UI, compatibility, tests, docs, out of scope).
2. `design.md` — current-state gap analysis, data model, algorithm + worked examples, write path,
   error handling, resolved config, correctness properties, risks.
3. `tasks.md` — phases 1–9 with dependencies, exact files, commands, and the all-planes + CI/CD
   checklist.
4. [`yrs-member-earlier-members.md`](yrs-member-earlier-members.md) — the original backlog note,
   retained as context (the three documents above supersede it where they differ).

## Origin

[`yrs-member-earlier-members.md`](yrs-member-earlier-members.md) — moved here from `myBacklog/`
(backlog candidate; Variant A chosen).
