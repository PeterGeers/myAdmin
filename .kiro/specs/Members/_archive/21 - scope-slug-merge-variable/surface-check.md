# Phase 4 — the surface check (task 9)

**Verdict: no frontend code was needed (DD-7), and the selector contract is now pinned by a test.**
The one remaining step is a human look at TEST, because it needs a browser session (recorded below).

## 9.1 — the selector contract (automated, DONE)

`frontend/src/components/members/analytics/memberFieldPicker.helpers.test.ts` gained a
`pickableFields` block (6 cases) proving the thing this whole design rests on:

| Case | Why it matters |
| --- | --- |
| `scope_slug` is offered beside the stored fields | a set's columns ARE a template's vocabulary; without this the token can never be written |
| it stays pickable although `read_only: true` + `origin: 'calculated'` | pickability must not depend on a write path |
| its bilingual label rides through | the picker renders "Scope-slug" / "Scope slug" with **no** frontend string (R6.1) |
| `visible: false` is honoured | a tenant can hide it like any other field (R6.2) |
| an entry without a key is dropped | the existing guard, unchanged |
| `null` config yields `[]` | defensive, unchanged |

Run: `cd frontend && npm test -- --run src/components/members/analytics/memberFieldPicker.helpers.test.ts`
→ **24 passed** (18 pre-existing + 6 new). No component change; no locale change.

## 9.2 — the served shape (verified) — the click-through is OWNER-PENDING

I cannot drive a browser from this environment, so the closest verifiable step was taken: resolving the
**real SAM registry** (no overlay) and applying the frontend's own selector predicate
(`key` non-empty and `visible !== false`) to the served rows.

| Served attribute | Value |
| --- | --- |
| `key` | `scope_slug` |
| `group` (storage bucket) | `membership` |
| `functional_group` (display section) | `membership` |
| `label` | `{nl: "Scope-slug", en: "Scope slug"}` |
| `type` | `string` |
| `order` | `51` |
| `origin` | `calculated` |
| `read_only` | `true` |
| `visible` | `true` |

`pickableFields`-equivalent includes `scope_slug`: **true** (30 of 30 served fields are pickable).
Calculated fields served: `years_member`, `membership_fee`, `scope_slug`, `application_year`,
`display_name`, `age`, `birthday`, `birth_day`, `birth_month`, `birth_year`, `birth_quarter`.

### What the OWNER still has to confirm on TEST

1. Deploy the SAM members stack to TEST (the field exists only once this change is deployed).
2. Members → Analytics → open a pivot set → the field selector lists **“Scope-slug”** (en) /
   **“Scope-slug”** (nl) in the **Membership** section.
3. Add it to a set → the table shows a slug per member (e.g. `noord-holland`); a member without a
   region shows nothing (the field is omitted, not blank).
4. Compose a mail from that set → the live preview renders the FIRST row's real slug (no token left
   visible), and a template written as `secretaris.{{scope_slug}}@h-dcn.nl` previews the full address.

If step 2 shows no field, the cause is a stale deployed module — not this spec (the registry is
proven above).

## Confirmed on TEST (owner, 2026-12-06)

The manual check above is **green**: the field is selectable in the pivot editor, it can be added to a
set, and the compose preview renders a real per-recipient value. The **Full Test Suite on `test` is
green** as well (SAM plane 4,277 tests / 0 failures; frontend + backend lint green).

**The name to use in a template is `scope_slug`** — write `{{scope_slug}}`, e.g.
`secretaris.{{scope_slug}}@h-dcn.nl`. The field's display name in the picker is *Scope slug* (section
*Membership*); the token and the display name differ on purpose (the token names the data, the label is
translated). Both are documented for end users in `docs/docs/members/delivery{,.en}.md`.
