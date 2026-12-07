> **STATUS: ACTIVE — graduated into `.kiro/specs/Members/21 - scope-slug-merge-variable/` (2026-12-05).**
>
> This document is the **normative, FROZEN rule** for the scope-value → email-safe slug derivation.
> It moved out of `myBacklog/` unchanged (content preserved verbatim below) because the work has
> started: `requirements.md` (R1), `design.md` (§4) and `tasks.md` (Phase 1) in this folder are the
> spec that implements it; the Members mail-merge exposes it as the reserved variable
> `{{scope_slug}}`.
>
> **A change to this rule is a BREAKING change to a public address contract.** It is not edited to fit
> the code — a future change needs a new spec plus a migration of the live mailboxes.

# myScope-Slug — scope value → email-safe slug (`{{scope_slug}}`)

## Goal
Define the frozen rule that turns a tenant's scope value (called `region` in h‑DCN) into a slug used as the email local‑part. The slug is exposed as the **only** merge variable `{{scope_slug}}`; prefix and domain stay static in each tenant's template.

## Contract
- Input: a raw scope value from the tenant's scope dimension (`region` in h‑DCN).
- Merge variable name: `{{scope_slug}}`.
- Transformation (ordered):
  1. Trim surrounding whitespace.
  2. Unicode NFKD, drop diacritic combining marks (é → e, ñ → n, ü → u).
  3. Lowercase.
  4. Replace every run of unsupported characters (whitespace, `/`, `\`, `_`, punctuation, symbols) with a single `-`.
  5. Collapse repeated `-` into one; strip leading/trailing `-`.
  6. Output must match `^[a-z0-9]+(-[a-z0-9]+)*$` (non-empty); otherwise reject at config load.
- The result must be unique per canonical scope value in a tenant (collision check at config load).

## Naming
| Concept | Name |
|---|---|
| Generic platform field | `scope` |
| h‑DCN tenant label | `region` |
| Derived email-safe string | `scope_slug` |
| Template variable | `{{scope_slug}}` |

## Worked examples
| Tenant | Raw scope value | `scope_slug` | Rendered address (h‑DCN) |
|---|---|---|---|
| h‑DCN | `Noord Holland` | `noord-holland` | `secretaris.noord-holland@h-dcn.nl` |
| h‑DCN | `Groningen/Drenthe` | `groningen-drenthe` | `secretaris.groningen-drenthe@h-dcn.nl` |
| h‑DCN | `  Zuid-Holland  ` | `zuid-holland` | `secretaris.zuid-holland@h-dcn.nl` |
| Any | `Café` | `cafe` | `secretaris.cafe@…` |
| Goodwin | `jan/katrel piet` | `jan-katrel-piet` | `peterjan-katrel-piet@goodwin.nl` |

Template usage (single variable only):
```html
<a href="mailto:secretaris.{{scope_slug}}@h-dcn.nl">secretaris.{{scope_slug}}@h-dcn.nl</a>
```

## Invariants
- **Frozen**: the slug is part of the public address contract; any change is a breaking change.
- **Valid local-part**: only `a-z`, `0-9`, `-`; total local-part (`secretaris.` + slug) must stay ≤ 64 chars, so the slug itself should be ≤ 53 chars.
- **No** `scope_email` / `full_email`; no app knowledge of real mailboxes.
