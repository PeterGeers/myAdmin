# Code Quality Improvement Prompt

A **local, source-focused** code-quality scan — no CI, no test suite. It hunts code that can be
**reduced or made consistent**: duplicate code, dead code, over-long files, and **code that bypasses
the project's own frameworks / shared building blocks** (a helper / hook / abstraction already exists).

> **Scope split.** Running the CI **Full Test Suite** and triaging failures is a SEPARATE task —
> `prompt-test-suite-results.md` (this dir). This prompt does NOT trigger workflows, download
> artifacts, or analyze test failures. It reads the source tree and produces an improvement spec.

Paste the `## Prompt` block into Kiro to run the scan and generate the improvement tasks.

---

## Prompt

Do a local code-quality scan of the repository and combine the findings into an actionable spec. Do
NOT run the test suite or CI — a static, source-level review. For each dimension capture concrete file
paths + line counts / match locations so the generated tasks are directly actionable.

**Exclude everywhere** except §8: test files, `.venv/`, `node_modules/`, `__pycache__/`, `build/`,
`dist/`, `.hypothesis/`, `mysql_data/`, `.agent-output/`, and `sam/**/.aws-sam/**`. §8 (missing tests)
deliberately READS test files — that is its signal.

### 1. File length (split candidates) — advisory

**Own the measurement, not the enforcement.** The hard **> 800-line ceiling** is ENFORCED by
`backend/scripts/check_file_length_ceiling.py` (rule home: `.kiro/steering/12-project-structure.md`
§"File size ceiling"; spec: `.kiro/specs/code-quality-maintenance/_archive/file-size-ceiling-guard/`) — not by
this scan. This dimension's job is the ADVISORY half: find over-long files (the usual home of
duplication + dead code), record the metrics below, and name WHAT to extract per file (a cohesive
helper, a sub-module, repeated blocks). If this scan reports a file over 800, the guard is broken —
record that as a finding; do not plan a split around it.

```bash
# Backend Python + frontend TS/TSX over 500 lines (flag > 1000 as critical)
find backend/src frontend/src -type f \( -name '*.py' -o -name '*.ts' -o -name '*.tsx' \) \
  -not -path '*/node_modules/*' -not -path '*/__pycache__/*' \
  -exec wc -l {} + | sort -rn | awk '$1 > 500 {print}' | head -60

# SAM plane too (module handlers grow quietly)
find sam -type f -name '*.py' -not -path '*/node_modules/*' -not -path '*/__pycache__/*' \
  -exec wc -l {} + | sort -rn | awk '$1 > 500 {print}' | head -40
```

Record **per plane and in total**: files 500–1000; files > 1000 (critical); files **> 800** (the
ceiling alert); and **total lines inside > 500-line files** (the mass — so a cycle cannot look like
progress by shaving a headline number while the mid-band grows).

### 2. Dead code

```bash
# Backend + SAM — ALWAYS via the repo wrapper. It resolves the PINNED vulture from backend/.venv
# (not on the root .venv PATH), scopes to source only, and drops the sam/tests fixture noise plus
# *.aws-sam* build copies (341 raw hits -> 0 real on 2026-12-01).
python3 scripts/dead_code_scan.py                    # canonical: both planes, source only, >=80
python3 scripts/dead_code_scan.py --include-tests    # reproduce the noisy all-files view
python3 scripts/dead_code_scan.py --show-binary      # which vulture (+ version) resolved

# Frontend: unused exports / files (heuristic — review before deleting)
grep -rn "export " frontend/src/ --include='*.ts' --include='*.tsx' | wc -l
```

Record each finding with confidence. Vulture ≥ 80 is high-signal; still verify a symbol is not
referenced dynamically (getattr, string dispatch, route/blueprint registration, a template, an
entry-point) before proposing removal.

### 3. Duplicate / near-duplicate code (code reduction)

```bash
# Repeated function/const signatures (candidates for a shared helper)
grep -rhoP '^\s*(def|async def)\s+\w+' backend/src sam --include='*.py' | sort | uniq -c | sort -rn | head -30
grep -rhoP 'export (async )?function \w+|export const \w+\s*=' frontend/src --include='*.ts' --include='*.tsx' | sort | uniq -c | sort -rn | head -30

# Copy-pasted blocks: grep a distinctive line (the same try/except envelope, the same fetch+unwrap,
# the same date-format) and see how many files repeat it.
```

Record: the duplicated pattern, every location, and the ONE place it should live (an existing helper
— see §4 — or a new shared one).

### 4. (Non-)use of frameworks / reusable building blocks  ← primary focus

The project ships shared abstractions; new code should USE them, not re-implement. Canonical helpers
live in steering `37-shared-building-blocks.md`, `30`/`31` (backend), `32` (frontend) and `35` (SAM).
Grep for bypasses:

```bash
# Backend DB: raw mysql.connector instead of DatabaseManager / dialect_helpers
grep -rn "import mysql.connector\|mysql\.connector\.connect" backend/src --include='*.py' \
  | grep -v "database.py\|scalability_manager.py"
# Raw SQL string-interpolation instead of parameterized %s (injection + bypass smell)
grep -rn "execute(.*f\"\|execute(.*%\s*(" backend/src --include='*.py' | head
# Backend auth: routes NOT using the shared decorators (@cognito_required/@tenant_required/@module_required)
grep -rLn "cognito_required\|tenant_required\|module_required" backend/src/routes --include='*.py'

# SAM DynamoDB: the repository is the SOLE touch-point (steering 35). A handler/router importing boto3
# or calling DynamoDB directly is a layering bypass (cross-tenant risk).
grep -rn "import boto3\|boto3\.\(resource\|client\)\|\.Table(\|\.query(\|\.scan(\|\.put_item(\|\.get_item(\|\.update_item(\|\.delete_item(" \
  sam --include='*.py' | grep -vE "/repository/|/tests/|dynamodb_client\.py|\.aws-sam/"
# SAM DynamoDB access goes through the shared services/dynamodb_client.py, never an inline boto3.resource.
grep -rn "boto3\.resource(\s*[Dd]ynamodb" sam --include='*.py' \
  | grep -vE "dynamodb_client\.py|/tests/|\.aws-sam/"

# SAM SHAPE boundary (steering 39): the greps above catch WHO touches DynamoDB; these catch WHAT shape
# leaves the repository. Raw record shape (field_overlay / overrides / fixed_overrides / dotted
# {group}.{key}) crossing into a domain service, an API response or a DTO is a boundary leak —
# consumers must get a RESOLVED domain view. This is the Members field-config drift class
# (Members/01 .../root-cause-analysis.md: the client was confined but the raw overlay was served anyway).
grep -rn "field_overlay\|fixed_overrides\|[\"']overrides[\"']" sam --include='*.py' \
  | grep -vE "/repository/|/tests/|\.aws-sam/"
# A repository exposing a RAW accessor (get_raw_* / *_overlay) on a cross-boundary path is the smell.
grep -rn "def get_raw_\|def .*_overlay\b" sam --include='*.py' | grep -vE "/tests/|\.aws-sam/"
# Frontend reconstructing storage identity (dotted {group}.{key}) or consuming raw overlay shape
# instead of the server's resolved view — the OTHER half of the same leak.
grep -rn "field_overlay\|fixed_overrides\|\`\${[^}]*group[^}]*}\.\${[^}]*key" frontend/src \
  --include='*.ts' --include='*.tsx' | grep -v "test"

# SAM FOOLPROOF-CRUD (ADR 0009 / steering 39 / spec "03 - config-fields-foolproof-crud"): the
# partial-overlay-overwrites-full-record defect (proven 3x) — HIGH-priority CORRECTNESS, not style.
# A write is a Change-Op merged onto the resolved record, NEVER a whole-record replace, and ONLY the
# Change-Op repository may touch the governance table directly.
# (a) Raw DynamoDB write (put/update/delete_item) on the governance table OUTSIDE the sanctioned
#     Change-Op write repo (allow-list mirrors check_sam_config_crud.py RAW_WRITE_ALLOWED_FILES).
grep -rn "put_item\|update_item\|delete_item" sam --include='*.py' \
  | grep -vE "/repository/projection_config_write_repository\.py|/migration/functional_groups_list_to_map\.py|/tests/|\.aws-sam/"
# (b) A handler/domain assembling a WHOLE functional_groups / overlay object (whole-record replace).
grep -rn "functional_groups\s*=\s*\[\|\"functional_groups\":\|'functional_groups':" sam frontend/src \
  --include='*.py' --include='*.ts' --include='*.tsx' \
  | grep -vE "/repository/|/tests/|__tests__|\.aws-sam/|field_resolver|projection_config_reader"
# (c) Frontend still writing the whole config#fields overlay instead of a per-identity Change-Op —
#     the retired overlay-model write path (spec 03 Phase 5).
grep -rn "saveMembersParameter(\s*['\"]field_overlay\|writeFieldConfig\|resolveWriteTarget" frontend/src \
  --include='*.ts' --include='*.tsx' | grep -v "test"

# SAM auth: handlers hand-rolling JWT/claim decoding instead of sam/shared (auth_utils /
# entitlement_claim — JWTVerifier, load_pool_registry, the decoded-entitlement helpers).
grep -rn "jwt\.decode\|jwks\|from jose\|import jwt\b" sam --include='*.py' \
  | grep -vE "/shared/|/tests/|\.aws-sam/"

# Frontend data fetching: direct axios/fetch instead of the shared service/api layer
grep -rn "axios\.\|fetch(" frontend/src --include='*.ts' --include='*.tsx' \
  | grep -v "src/services/\|apiService\|test"
# Frontend filters/tables: bespoke code instead of the shared framework (GenericFilter / the Table
# Filter Framework / shared hooks) — grep for local re-impls.
grep -rn "useState.*filter\|\.filter(.*includes(" frontend/src --include='*.tsx' | head
# Frontend UI: hardcoded values instead of the Chakra theme / shared components
grep -rn "#[0-9a-fA-F]\{6\}\|colorScheme=" frontend/src --include='*.tsx' | head
```

For each hit decide: a legitimate low-level site (the helper's own implementation, an intentional
exception) or a bypass to migrate to the shared block? Record bypasses with the block they should
adopt.

### 5. Type safety

```bash
# Frontend: explicit `any` in production code (not tests)
grep -rn ":\s*any\b\|as any\|<any>" frontend/src --include='*.ts' --include='*.tsx' \
  | grep -v "__tests__\|\.test\." | head -40
# Backend: public service/route functions missing return/param type hints (heuristic)
grep -rn "def \w\+(" backend/src/services backend/src/routes --include='*.py' | grep -v "->" | head -40
# SAM: handler/domain/repository functions missing a return type hint (same heuristic)
grep -rn "def \w\+(" sam --include='*.py' | grep -vE "/tests/|\.aws-sam/" | grep -v "->" | head -40
```

### 6. Mobile compliance (frontend)

Every component that renders UI, handles interaction or affects layout must be mobile-optimized unless
it carries an explicit exemption marker. Flag: fixed pixel widths/heights that don't adapt (use
`%`/`rem`/`vw`/`clamp()` or breakpoints); missing responsive breakpoints (no media query, no Tailwind
`sm:`/`md:`, no Chakra `{ base, md }` / `useBreakpointValue`); touch targets < 44x44px; horizontal
overflow (wide tables/grids without `overflow-x` or a stacked/card fallback); hover-only interactions
with no tap equivalent; non-responsive font sizes/spacing; and a missing
`<meta name="viewport" content="width=device-width, initial-scale=1">` in `index.html`.

**Exempt** only with an explicit marker — a `// mobile-exempt: <reason>` comment, a
`data-mobile-exempt` attribute, or a documented exemption-list entry. Record exempt items separately.

```bash
# Fixed pixel widths (heuristic — review matches)
grep -rn "width:\s*[0-9]\{3,\}px\|minWidth:\s*[0-9]\{3,\}\|min-width:\s*[0-9]\{3,\}px" frontend/src/ \
  --include="*.ts" --include="*.tsx" --include="*.css" | grep -vi "mobile-exempt"
# Components with no responsive breakpoints
grep -rLn "@media\|sm:\|md:\|lg:\|breakpoints\|useMediaQuery\|useBreakpointValue" frontend/src/ \
  --include="*.tsx" | grep -vi "mobile-exempt"
# Hover-only interactions
grep -rn ":hover\|_hover" frontend/src/ --include="*.css" --include="*.tsx" | grep -vi "mobile-exempt"
# Explicitly exempt items (record separately, do not flag)
grep -rn "mobile-exempt" frontend/src/
```

### 7. Stale documentation (light pass)

Flag docs that clearly no longer match the code (reference deleted modules, old endpoints, retired
frameworks). Lowest-priority signal.

### 8. Missing tests (test coverage gaps)

Find source modules/components that ship WITHOUT a paired test — a static, filename-level heuristic
(this prompt does not run the suite; execution/coverage is `prompt-test-suite-results.md`'s job). The
conventions (steering `34-backend-testing.md`, `33-frontend-testing.md`): backend `backend/src/**` is
tested under `backend/tests/**`, SAM `sam/**` under `sam/tests/**`, frontend `frontend/src/**` in a
sibling `__tests__/` dir or a co-located `*.test.ts(x)`. A module is a **candidate** when no test file
references it by name (by import or by a `test_<name>` / `<name>.test` filename).

```bash
# Backend: src modules with NO test file referencing them (by basename). Skip dunder/init,
# migrations, and pure __main__ entrypoints.
for f in $(find backend/src -name '*.py' -not -name '__init__.py' -not -path '*/__pycache__/*'); do
  base=$(basename "$f" .py)
  grep -rql -e "import .*\b$base\b" -e "from .*\b$base\b" backend/tests --include='*.py' 2>/dev/null \
    || echo "NO-TEST  $f"
done | head -60

# SAM: same heuristic against sam/tests.
for f in $(find sam -name '*.py' -not -name '__init__.py' -not -path '*/tests/*' -not -path '*/__pycache__/*'); do
  base=$(basename "$f" .py)
  grep -rql "\b$base\b" sam/tests --include='*.py' 2>/dev/null || echo "NO-TEST  $f"
done | head -60

# Frontend: components/pages/hooks/services with NO co-located *.test.* and NO __tests__ reference.
# Exclude type-only files, index barrels, and files that ARE tests/mocks.
for f in $(find frontend/src -name '*.ts' -o -name '*.tsx' \
    | grep -vE '\.(test|spec)\.|/__tests__/|/__mocks__/|\.d\.ts$|/index\.(ts|tsx)$'); do
  base=$(basename "$f" | sed -E 's/\.(ts|tsx)$//')
  grep -rql "\b$base\b" frontend/src --include='*.test.ts' --include='*.test.tsx' 2>/dev/null \
    || echo "NO-TEST  $f"
done | head -80
```

Not every file needs its own test — barrels/indexes, types-only files, generated code, config and
trivial glue are legitimately untested. For each candidate decide: **genuinely untested behavior**
(service, route/handler, hook, non-trivial component, pure-logic util with branches → propose a test
task sized by surface) or **test-exempt** (record separately, do NOT count as a gap). Prefer extending
an existing sibling test file over a new one. Unlike the other dimensions, §8 READS test files (they
are the signal), so do not exclude them here.

### 9. Steering & skills files — correctness, relevance, compactness

`.kiro/steering/*.md` and `.kiro/skills/*.md` are **always-on context for the AI tooling as the prime
audience**: a wrong file costs tokens every turn *and* misleads every future change, so a defect here
is a correctness bug, not a doc nit. Review order: **correctness → relevance → compactness**. Cap:
**100 lines** (§9c).

#### 9a. Correctness — does it load, and does it match reality?

```bash
# Front-matter must open with a bare '---' on line 1 and close within 6 lines. A leading space or a
# stray line before it disables the whole file's inclusion mode SILENTLY (Kiro never loads it).
for f in .kiro/steering/*.md .kiro/skills/*.md; do
  l1=$(sed -n '1p' "$f")
  end=$(awk 'NR>1 && /^---$/{print NR; exit}' "$f")
  [ "$l1" = "---" ] || echo "BAD-OPEN   $f  L1=[$l1]"
  { [ -n "$end" ] && [ "$end" -le 6 ]; } || echo "BAD-CLOSE  $f"
done

# The mode must be legal, and fileMatch MUST carry a fileMatchPattern (a fileMatch file without a
# pattern never loads when it is actually needed).
grep -rn 'inclusion:' .kiro/steering .kiro/skills | grep -vE 'inclusion: (auto|fileMatch|manual)$'
grep -rln 'inclusion: fileMatch' .kiro/steering .kiro/skills | while read -r f; do
  grep -q 'fileMatchPattern:' "$f" || echo "MATCH-MODE-WITHOUT-PATTERN $f"
done

# THREE places restate each file's mode (the file itself, 00-index.md, .clinerules). Reconcile all
# three, or "what is always in context" is whatever happens to be true, not what the tables claim.
grep -H 'inclusion:' .kiro/steering/*.md .kiro/skills/*.md | sed 's|\.kiro/||'
sed -n '/^| Mode |/,/^$/p' .kiro/steering/00-index.md
grep -nE '`(auto|fileMatch|manual)`|\.kiro/skills/' .clinerules

# Every artifact a file names must still exist — a stale command/path in an always-on file is worse
# than a stale doc, because it is read (and trusted) on every turn.
grep -rhoE 'scripts/[A-Za-z0-9_./-]+\.(sh|py)' .kiro/steering .kiro/skills | sort -u \
  | while read -r p; do [ -e "$p" ] || echo "MISSING-SCRIPT   $p"; done
grep -rhoE '\.github/workflows/[A-Za-z0-9_.-]+\.yml' .kiro/steering .kiro/skills | sort -u \
  | while read -r p; do [ -e "$p" ] || echo "MISSING-WORKFLOW $p"; done
grep -rhoE '\.kiro/[A-Za-z0-9_./-]+\.md' .kiro/steering .kiro/skills .clinerules | sort -u \
  | while read -r p; do [ -e "$p" ] || echo "DANGLING-REF     $p"; done
# A required-check context named by a ruleset must be produced by a workflow that exists.
grep -rhoE '"context": "[^"]+"' .github/rulesets/*.json | sed 's/.*: "//;s/"$//' | sort -u
```

Record each finding as **correctness** (the file does not load, or it names something that no longer
exists — blocks, because it misleads every turn) vs **cosmetic**.

#### 9b. Relevance — still true, still needed, and not living in two homes?

Steering's own rule is *facts live in exactly one place*; a second copy is a future contradiction.

```bash
# The same section topic in 2+ files is the classic two-homes violation (pointer vs restatement).
grep -rh '^## ' .kiro/steering/*.md | sort | uniq -c | sort -rn | awk '$1 > 1'
# Superseded prose: features the code has retired but the file still describes.
grep -rn 'TODO\|deprecated\|no longer\|obsolete\|placeholder' .kiro/steering .kiro/skills
```

For each file decide: **keep** / **trim to a pointer** (the fact belongs in another file) / **merge**
into a sibling / **retire** (topic gone). An orphan skill (one `.clinerules` never lists, or a
`.clinerules` skill with no file) is a relevance defect.

#### 9c. Compactness — the 100-line ceiling

**Every steering and skills file is capped at 100 lines** — these files are written for the AI tooling;
the context window is the budget. A longer file is, almost by definition, restating a fact that belongs
elsewhere, carrying human-oriented narrative, or owning two topics.

```bash
# Over-budget files — the ceiling is a HARD 100 lines. Worst offenders first.
wc -l .kiro/steering/*.md .kiro/skills/*.md | sort -rn | awk '$1 > 100 && $2 != "total"'
```

Triage every over-budget file in this order: **1. split by topic** (two prefixed files, both under the
ceiling); **2. extract to the one home** (a section restating another file's fact becomes a one-line
pointer `→ <nd-other-file>.md`, never a summary); **3. cut human narrative** (rationale, history,
worked examples the agent does not act on — keep the rule, command, table, path); **4. densify** (fold
duplicate bullets, prefer a table row to a paragraph). Record per file: mode, current line count,
target ≤ 100, verdict (keep / split / trim / merge / retire) and the exact sections to cut or convert
into pointers. **Never trim a fact with no other home — move it first, then cut.**

---

## Generate the spec

Create a new spec at
`.kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-YYYY-MM-DD/` (today's date —
the dated spec folders live under the `code-quality-fixes/` subdirectory). Conform to Kiro spec
conventions: `requirements.md`, `tasks.md`, `tasks.meta.json` (seed
`{"pbtResults":{},"executionHistory":{}}`), and `.config.kiro`
(`{"specId":"<uuid>","workflowType":"requirements-first","specType":"bugfix"}`).

**requirements.md** — one findings bullet per dimension, counts split by plane (backend / sam /
frontend):

- **§1 File length:** N files 500–1000, M > 1000 (critical), K **> 800**, and T total lines inside
  > 500-line files; keep the mid-band numbers alongside the headline.
- **§2 Dead code:** N items (with confidence). **§3 Duplicates:** N patterns + repeat counts +
  locations. **§4 Bypasses:** N sites re-implementing a shared block, by plane, each with the block to
  adopt.
- **§4 ⚑ SAM shape-leak (steering 39):** N sites where raw record shape crosses the repository
  boundary — a raw-shape key in a domain/response/DTO, a repository `get_raw_*` / `*_overlay` accessor
  on a cross-boundary path, or a frontend rebuilding storage identity — each with the resolved view to
  use instead.
- **§4 ⚑ SAM foolproof-CRUD (ADR 0009 / steering 39 / spec `03 - config-fields-foolproof-crud`):** N
  sites that can corrupt a `config#*` record — a raw `put_item`/`update_item`/`delete_item` outside the
  Change-Op repo, a WHOLE `functional_groups`/overlay payload, or a frontend writing the whole
  `field_overlay` — **HIGH-priority CORRECTNESS**, each with the Change-Op it should use instead.
- **§5 Type safety:** N issues by plane. **§6 Mobile:** N not optimized (+ M exempt, listed
  separately). **§7 Stale docs:** N outdated files.
- **§8 Missing tests:** N files with no paired test, by plane and risk tier (+ M test-exempt).
- **§9 Steering & skills:** N correctness defects (bad front-matter, illegal/missing `inclusion`,
  `fileMatch` without `fileMatchPattern`, a named script/workflow/path/ruleset context that no longer
  exists, or a mode disagreement across the file / `00-index.md` / `.clinerules`), M relevance issues (a
  topic in two homes, superseded prose, an orphan skill) and K files over the **100-line ceiling** —
  each with a verdict (keep / trim to pointer / merge / retire).

**tasks.md** — tasks grouped by priority; each names the file path(s), the action, effort (S ≤ 30 min /
M ≤ 2 h / L > 2 h) and a verification note. **High** = duplicate-code consolidation and framework-bypass
migrations with broad reach (a repeated pattern across many files; a DB/auth/service-layer bypass with
security or consistency risk), plus dead-code removal that materially shrinks the surface. **Medium** =
files > 1000 split into cohesive modules; remaining bypasses; type-safety gaps in service/route layers.
**Low** = files 500–1000 refactored opportunistically; minor `any`/type-hint gaps; stale docs.

Priorities: Mobile by user impact (High = unusable-on-mobile on a primary flow; Medium =
degraded-but-usable; Low = cosmetic on secondary/admin screens). Missing tests by risk (High = untested
auth/DB/money/tenant-scoping logic and API route / Lambda handlers; Medium = services, hooks,
non-trivial components; Low = simple utils / leaf components), each naming the source file, the sibling
test to extend (or new test path) and the branches to cover. Steering/skills by blast radius (High =
correctness: a file that never loads or names a gone script/workflow/ruleset context; Medium =
relevance and over-budget trims — an always-on file is the token budget).

Do NOT fix the issues in this pass — only generate the spec with the analysis and task list.

## Compare with the previous run

Check `.kiro/specs/code-quality-maintenance/code-quality-fixes/` for the most recent previous
`code-quality-fixes-YYYY-MM-DD/`. If one exists:

1. Are the counts going down (fewer duplicates, smaller files, fewer bypasses)?
2. Flag **recurring** items that were meant to be fixed last cycle but reappear.
3. Flag **new** debt introduced since (a fresh > 1000-line file, a new framework bypass).
4. Add a "Lessons / Recurring Issues" section to `requirements.md`.

---

## Terminal Rules

**Bash/Linux only** (full rules: steering `41-shell-environment.md`): workspace is WSL Ubuntu at
`/home/peter/projects/myAdmin`; limit output with `2>&1 | head -N`; empty output ≠ failure — judge by
the in-band `<<<DONE marker=$?>>>` marker, and if output is swallowed, redirect under `.agent-output/`
and read that file.

---

## Principles when executing the generated tasks

1. **Reuse before rewrite.** Check for an existing helper/component first (steering
   `37-shared-building-blocks.md`; grep services/hooks/utils) and adopt it over a parallel
   implementation — the point is to REDUCE code.
2. **Keep raw store shape inside the repository (SAM).** A store's raw shape + its client belong to
   ONE repository (steering `39`): move the logical→physical translation INTO it, returning a RESOLVED
   domain view for reads and accepting a write by DOMAIN IDENTITY (field `key` + the change). Never
   "fix" a leak by reshaping it in the handler/frontend. Prove the round-trip against a REAL record
   (e.g. the `h-dcn` `config#fields` row), not a hand-built fixture (spec 11: *trust runs, not
   inference*).
3. **Consolidate duplicates into ONE home** and migrate every call site in the same change — no
   half-migrated split.
4. **Verify a symbol is truly dead before deleting** (Vulture ≥ 80 is high-signal, but confirm no
   dynamic reference — getattr, string dispatch, route/blueprint registration, a template, an
   entry-point). Prefer deletion over commenting-out.
5. **Split large files along cohesion seams:** one concern per module, keep the public import surface
   stable (re-export from the original module path), change behavior in zero places.
6. **A behavior change drags its tests along** (steering "Change-With-Tests Contract" in `30` / `32`);
   a pure move/rename needs none, but run the affected tests.
7. **Mobile-first is the default** (responsive units/breakpoints, ≥ 44x44px tap targets, a mobile
   fallback for wide tables/grids, a tap equivalent for hover-only). Record exemptions with a reason —
   never silently skip.
