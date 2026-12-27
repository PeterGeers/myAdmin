# Navigation Restructure Spec

## Status: Draft

## Overview

Reorganize the FIN and ZZP module navigation from flat button lists into logical groups that reflect the workflow: Import → Transactions → Validation → Budget → Reports.

## Reading Order

1. `requirements.md` — What changes, acceptance criteria
2. `design.md` — Technical approach, component changes
3. `tasks.md` — Implementation checklist

## Related Documents

- Original discussion and design decisions came from a `myBacklog/findings.md` scratchpad (gitignored, since removed); the durable record is this spec.
- `frontend/src/App.tsx` — Current navigation rendering
- `frontend/src/components/BankingProcessor.tsx` — Current tabs being split out

## Change Log

| Date       | Change        |
| ---------- | ------------- |
| 2026-08-04 | Initial draft |
