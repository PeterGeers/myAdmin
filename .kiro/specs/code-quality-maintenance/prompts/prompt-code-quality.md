# Code Quality Improvement Prompt

A **local, source-focused** code-quality scan — no CI, no test-suite execution. It looks
for ways to make the codebase smaller and more consistent: **code reduction, duplicate
code, dead code, over-long files, and the (non-)use of the project's own frameworks /
reusable building blocks** (people re-implementing something a shared helper, hook, or
abstraction already provides).

> **Scope split.** Running the CI **Full Test Suite** and triaging test/lint failures is a
> SEPARATE task — see `prompt-test-suite-results.md` in this same directory. This prompt does
> NOT trigger workflows, download CI artifacts, or analyze test failures. It reads the
> source tree and produces a code-quality improvement spec.

Paste this into Kiro to run the analysis and generate improvement tasks automatically.

---

## Prompt

Perform a local code-quality scan of the repository and combine the findings into an
actionable spec. Do NOT run the test suite or CI — this is a static, source-level review.

Analyze the following dimensions. For each, capture concrete file paths + line counts /
match locations so the generated tasks are directly actionable.

**Exclude everywhere** (all dimensions below): test files, `.venv/`, `node_modules/`,
`__pycache__/`, `build/`, `dist/`, `.hypothesis/`, `mysql_data/`, `.agent-output/`. Section 8
(missing tests) is the one exception — it deliberately reads test files to detect coverage gaps.

### 1. File length (split candidates)

Find over-long source files — they are the usual home of duplication and dead code.

```bash
# Backend Python + frontend TS/TSX over 500 lines (flag > 1000 as critical)
find backend/src frontend/src -type f \( -name '*.py' -o -name '*.ts' -o -name '*.tsx' \) \
  -not -path '*/node_modules/*' -not -path '*/__pycache__/*' \
  -exec wc -l {} + | sort -rn | awk '$1 > 500 {print}' | head -60

# SAM plane too (module handlers grow quietly)
find sam -type f -name '*.py' -not -path '*/node_modules/*' -not -path '*/__pycache__/*' \
  -exec wc -l {} + | sort -rn | awk '$1 > 500 {print}' | head -40
```

Record, per plane (backend / sam / frontend) and in total:

- **files 500–1000 lines** and **files > 1000 lines** (critical);
- **files > 800 lines** — the mid-band trigger task 14 uses for opportunistic splits; and
- **total lines inside > 500-line files** — the mass, not just the count, so a cycle cannot
  look like progress by shaving a headline number while the mid-band grows.

For each large file, note WHAT could be extracted (a cohesive helper, a sub-module, repeated
blocks).

### 2. Dead code

```bash
# Backend + SAM — ALWAYS via the repo wrapper. It resolves the PINNED vulture from
# backend/.venv (it is not on the root .venv PATH), scopes to source only, and drops the
# sam/tests fixture noise (341 raw hits -> 0 real on 2026-12-01) plus *.aws-sam* build copies.
python3 scripts/dead_code_scan.py                    # canonical: both planes, source only, >=80
python3 scripts/dead_code_scan.py --include-tests    # reproduce the noisy all-files view
python3 scripts/dead_code_scan.py --show-binary      # which vulture (+ version) resolved

# Frontend: unused exports / files (heuristic — review before deleting)
# Look for exported symbols never imported elsewhere, and orphaned components.
grep -rn "export " frontend/src/ --include='*.ts' --include='*.tsx' | wc -l
```

Record each finding with confidence. Vulture at ≥ 80 is high-signal; still verify a symbol
is not referenced dynamically (getattr, string dispatch, route registration) before proposing removal.

### 3. Duplicate / near-duplicate code (code reduction)

Find repeated logic that should be collapsed into one shared implementation.

```bash
# Repeated function/const signatures (candidates for a shared helper)
grep -rhoP '^\s*(def|async def)\s+\w+' backend/src sam --include='*.py' | sort | uniq -c | sort -rn | head -30
grep -rhoP 'export (async )?function \w+|export const \w+\s*=' frontend/src --include='*.ts' --include='*.tsx' | sort | uniq -c | sort -rn | head -30

# Copy-pasted blocks: look for identical multi-line snippets (e.g. the same try/except
# envelope, the same fetch+unwrap, the same date-format). Grep a distinctive line and see
# how many files repeat it.
```

Record: the duplicated pattern, every location it appears, and the single place it should
live (an existing helper if one exists — see §4 — or a new shared one).

### 4. (Non-)use of frameworks / reusable building blocks  ← primary focus

The project ships shared abstractions; new code should USE them rather than re-implement.
Flag hand-rolled code that bypasses an existing, documented building block. Check the
project's own conventions (steering `37-shared-building-blocks.md`, `30-backend-api-flask-mysql.md`,
`31-backend-database-flask-mysql.md`, `32-frontend-ui.md`, and — for the SAM plane —
`35-sam-module-architecture-sam.md`) for the canonical helpers, then grep for bypasses:

```bash
# Backend DB: raw mysql.connector instead of DatabaseManager / dialect_helpers
grep -rn "import mysql.connector\|mysql\.connector\.connect" backend/src --include='*.py' \
  | grep -v "database.py\|scalability_manager.py"
# Raw SQL string-interpolation instead of parameterized %s (injection + bypass smell)
grep -rn "execute(.*f\"\|execute(.*%\s*(" backend/src --include='*.py' | head

# Backend auth: routes NOT using the shared decorators (@cognito_required/@tenant_required/@module_required)
grep -rLn "cognito_required\|tenant_required\|module_required" backend/src/routes --include='*.py'

# SAM DynamoDB: the repository is the SOLE DynamoDB touch-point (steering 35). A handler/router
# that imports boto3 or calls DynamoDB directly is a layering bypass (cross-tenant risk).
grep -rn "import boto3\|boto3\.\(resource\|client\)\|\.Table(\|\.query(\|\.scan(\|\.put_item(\|\.get_item(\|\.update_item(\|\.delete_item(" \
  sam --include='*.py' | grep -vE "/repository/|/tests/|dynamodb_client\.py|\.aws-sam/"
# SAM DynamoDB access should go through the shared services/dynamodb_client.py, not a raw
# boto3.resource('dynamodb') built inline in a repository.
grep -rn "boto3\.resource(\s*[\"']dynamodb" sam --include='*.py' \
  | grep -vE "dynamodb_client\.py|/tests/|\.aws-sam/"
# SAM DATA-SHAPE boundary (steering 39): the above catch WHO calls DynamoDB; this catches WHAT
# shape leaves the repository. Raw record shape (field_overlay / overrides / fixed_overrides /
# dotted {group}.{key} keys) crossing into a domain service, an API response, or a DTO is a
# boundary leak — consumers must receive a RESOLVED domain view, never the physical layout.
# This is the exact class that caused the Members field-config drift (root-cause-analysis.md):
# the client WAS confined, but the raw overlay shape was served to the frontend anyway.
grep -rn "field_overlay\|fixed_overrides\|[\"']overrides[\"']" sam --include='*.py' \
  | grep -vE "/repository/|/tests/|\.aws-sam/"
# A repository exposing a RAW accessor (get_raw_* / *_overlay) on a cross-boundary path is the
# smell that enables the leak — a repository returns resolved views, not the stored item (steering 39).
grep -rn "def get_raw_\|def .*_overlay\b" sam --include='*.py' \
  | grep -vE "/tests/|\.aws-sam/"
# Frontend: reconstructing storage identity (dotted {group}.{key}) or consuming raw overlay shape
# instead of the server's resolved view — the OTHER half of the same leak (steering 39).
grep -rn "field_overlay\|fixed_overrides\|\`\${[^}]*group[^}]*}\.\${[^}]*key" frontend/src \
  --include='*.ts' --include='*.tsx' | grep -v "test"
# SAM FOOLPROOF-CRUD violations (ADR 0009 / steering 39 / spec "03 - config-fields-foolproof-crud").
# The partial-overlay-overwrites-full-record defect (root-cause-analysis.md, proven 3×): a write must
# be a Change-Op merged onto the resolved record, NEVER a whole-record replace, and ONLY the
# Change-Op repository may touch the governance table directly.
# (a) Raw DynamoDB write (put_item/update_item/delete_item) on the GOVERNANCE table OUTSIDE the
#     sanctioned Change-Op write repository — a bypass of the Change-Op service that can truncate the
#     row. Allow-list mirrors check_sam_config_crud.py RAW_WRITE_ALLOWED_FILES (the executable guard):
#     the Change-Op write repo + the one-time C6 LIST->MAP migration are the ONLY sanctioned writers.
grep -rn "put_item\|update_item\|delete_item" sam --include='*.py' \
  | grep -vE "/repository/projection_config_write_repository\.py|/migration/functional_groups_list_to_map\.py|/tests/|\.aws-sam/"
# (b) A handler/domain assembling or sending a WHOLE functional_groups / overlay object (whole-record
#     replace smell) instead of a per-identity Change-Op (set_group/set_field/delete_*).
grep -rn "functional_groups\s*=\s*\[\|\"functional_groups\":\|'functional_groups':" sam frontend/src \
  --include='*.py' --include='*.ts' --include='*.tsx' \
  | grep -vE "/repository/|/tests/|__tests__|\.aws-sam/|field_resolver|projection_config_reader"
# (c) Frontend still writing the whole config#fields overlay (saveMembersParameter('field_overlay', …))
#     instead of a Change-Op by identity — the retired overlay-model write path (spec 03 Phase 5).
grep -rn "saveMembersParameter(\s*['\"]field_overlay\|writeFieldConfig\|resolveWriteTarget" frontend/src \
  --include='*.ts' --include='*.tsx' | grep -v "test"
# For each hit: is it the ONE sanctioned Change-Op repository/service (allowed), or a bypass that can
# overwrite base definitions / truncate the catalog? A bypass is a HIGH-priority correctness finding,
# not a style nit — it is the exact class behind the Members config corruptions.
# SAM auth: handlers hand-rolling JWT/claim decoding instead of sam/shared (auth_utils /
# entitlement_claim — JWTVerifier, load_pool_registry, the decoded-entitlement helpers).
grep -rn "jwt\.decode\|jwks\|from jose\|import jwt\b" sam --include='*.py' \
  | grep -vE "/shared/|/tests/|\.aws-sam/"

# Frontend data fetching: direct axios/fetch instead of the shared service/api layer
grep -rn "axios\.\|fetch(" frontend/src --include='*.ts' --include='*.tsx' \
  | grep -v "src/services/\|apiService\|test"
# Frontend filters/tables: bespoke table/filter code instead of the shared framework
#   (GenericFilter / the Table Filter Framework / shared hooks) — grep for local re-impls.
grep -rn "useState.*filter\|\.filter(.*includes(" frontend/src --include='*.tsx' | head

# Frontend UI: hardcoded values instead of the Chakra theme / shared components
grep -rn "#[0-9a-fA-F]\{6\}\|colorScheme=" frontend/src --include='*.tsx' | head
```

For each hit, decide: is this a legitimate low-level site (the helper's own
implementation, an intentional exception) or a bypass that should be migrated to the shared
building block? Record the bypasses with the specific building block they should adopt.

### 5. Type safety

```bash
# Frontend: explicit `any` in production code (not tests)
grep -rn ":\s*any\b\|as any\|<any>" frontend/src --include='*.ts' --include='*.tsx' \
  | grep -v "__tests__\|\.test\." | head -40

# Backend: public service/route functions missing return/param type hints (heuristic)
grep -rn "def \w\+(" backend/src/services backend/src/routes --include='*.py' \
  | grep -v "->" | head -40

# SAM: handler/domain/repository functions missing a return type hint (same heuristic).
grep -rn "def \w\+(" sam --include='*.py' \
  | grep -vE "/tests/|\.aws-sam/" | grep -v "->" | head -40
```

### 6. Mobile compliance (frontend)

Every frontend function/component that renders UI, handles interaction, or affects layout
must be mobile-optimized unless it carries an explicit exemption marker. Flag:

- Fixed pixel widths/heights that don't adapt (`width: 1200px`, non-responsive `min-width`) instead of responsive units (`%`, `rem`, `vw`, `clamp()`) or breakpoints.
- Missing responsive breakpoints — desktop-only layouts with no mobile/tablet handling (no media queries, no Tailwind `sm:`/`md:`, no MUI/Chakra `{ base, md }` props / `useBreakpointValue`).
- Touch targets smaller than 44x44px.
- Horizontal-overflow risks — wide tables/grids/flex rows without `overflow-x` handling or a stacked/card mobile fallback.
- Hover-only interactions with no touch/tap equivalent.
- Non-responsive font sizes / spacing hardcoded for desktop.
- Viewport meta — confirm `index.html` has `<meta name="viewport" content="width=device-width, initial-scale=1">`.

A component is **exempt** only with an explicit marker — a `// mobile-exempt: <reason>` comment,
a `data-mobile-exempt` attribute, or a documented exemption-list entry. Record exempt items
separately (do not count them as violations).

```bash
# Fixed pixel widths (heuristic — review matches)
grep -rn "width:\s*[0-9]\{3,\}px\|minWidth:\s*[0-9]\{3,\}\|min-width:\s*[0-9]\{3,\}px" frontend/src/ --include="*.ts" --include="*.tsx" --include="*.css" | grep -vi "mobile-exempt"
# Components with no responsive breakpoints
grep -rLn "@media\|sm:\|md:\|lg:\|breakpoints\|useMediaQuery\|useBreakpointValue" frontend/src/ --include="*.tsx" | grep -vi "mobile-exempt"
# Hover-only interactions
grep -rn ":hover\|_hover" frontend/src/ --include="*.css" --include="*.tsx" | grep -vi "mobile-exempt"
# Explicitly exempt items (record separately, do not flag)
grep -rn "mobile-exempt" frontend/src/
```

### 7. Stale documentation (light pass)

Flag docs that clearly no longer match the code (reference deleted modules, old endpoints,
retired frameworks). Keep this light — it is the lowest-priority signal.

### 8. Missing tests (test coverage gaps)

Find source modules/components that ship WITHOUT a paired test — a static, filename-level
heuristic (this prompt does not run the suite; execution/coverage is `prompt-test-suite-results.md`'s
job). The project's test-location conventions (steering `34-backend-testing.md`,
`33-frontend-testing.md`): backend source `backend/src/**` is tested under `backend/tests/**`,
SAM source `sam/**` under `sam/tests/**`, and frontend source under `frontend/src/**` is tested
either in a sibling `__tests__/` dir or a co-located `*.test.ts(x)` file.

A source file is a **missing-test candidate** when no test file references it by name. Heuristic:
derive each source module's basename and check whether any test file mentions it (by import or by a
`test_<name>` / `<name>.test` filename).

```bash
# Backend: src modules with NO matching test file referencing them (by module basename).
# Skip dunder/init, migrations, and pure __main__ entrypoints.
for f in $(find backend/src -name '*.py' -not -name '__init__.py' -not -path '*/__pycache__/*'); do
  base=$(basename "$f" .py)
  grep -rql -e "import .*\b$base\b" -e "from .*\b$base\b" backend/tests --include='*.py' 2>/dev/null \
    || echo "NO-TEST  $f"
done | head -60

# SAM: same heuristic against sam/tests.
for f in $(find sam -name '*.py' -not -name '__init__.py' -not -path '*/tests/*' -not -path '*/__pycache__/*'); do
  base=$(basename "$f" .py)
  grep -rql -e "\b$base\b" sam/tests --include='*.py' 2>/dev/null || echo "NO-TEST  $f"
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

Not every source file needs its own test — thin re-export barrels, generated code, pure type
declarations, config, and trivial glue are legitimately untested. For each candidate, decide:

- **Genuinely untested behavior** (a service, route/handler, hook, non-trivial component, or a
  pure-logic util with branches) → propose a test task, sized by surface area.
- **Legitimately test-exempt** (barrel/index, types-only, generated, trivial pass-through) →
  record separately, do NOT count as a gap.

Prioritize the gaps by risk: **untested auth / DB / money / tenant-scoping logic and API
route/Lambda handlers rank highest** (a silent break there is expensive); leaf presentational
components and simple formatters rank lowest. Prefer filling a gap by extending an existing
sibling test file over creating a brand-new one where that fits the convention.

Applies the global excludes (`.venv/`, `node_modules/`, `__pycache__/`, `build/`, `dist/`,
`.hypothesis/`, `mysql_data/`, `.agent-output/`) — but, unlike the other dimensions, this one
READS test files (they are the signal for what is / isn't covered), so do not exclude them here.

### 9. Steering & skills files — compactness, relevance, correctness

`.kiro/steering/*.md` and `.kiro/skills/*.md` are **always-on context written for the AI tooling as
the prime audience**: a wrong file costs tokens on every turn *and* silently misleads every future
change, so treat a steering defect as a correctness bug, not a doc nit. Every file is capped at
**100 lines** (§9c) — the agent's context window is the budget; a human skimming the file is a side
benefit, never the design target. Order matters — **correctness → relevance → compactness**; there
is no point tightening a file that lies.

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

# The mode must be a legal value, and fileMatch MUST carry a fileMatchPattern
# (a fileMatch file without a pattern never loads when it is actually needed).
grep -rn 'inclusion:' .kiro/steering .kiro/skills | grep -vE 'inclusion: (auto|fileMatch|manual)$'
grep -rln 'inclusion: fileMatch' .kiro/steering .kiro/skills | while read -r f; do
  grep -q 'fileMatchPattern:' "$f" || echo "MATCH-MODE-WITHOUT-PATTERN $f"
done

# THREE places restate each file's mode (the file itself, 00-index.md, .clinerules). Reconcile all
# three, or "what is always in context" is whatever happens to be true, not what the tables claim.
grep -H 'inclusion:' .kiro/steering/*.md .kiro/skills/*.md | sed 's|\.kiro/||'
sed -n '/^| Mode |/,/^$/p' .kiro/steering/00-index.md
grep -nE '`(auto|fileMatch|manual)`|\.kiro/skills/' .clinerules
```

Every artifact a file names must still exist — a stale command or path in an always-on file is
worse than a stale doc, because it is read (and trusted) on every turn:

```bash
grep -rhoE 'scripts/[A-Za-z0-9_./-]+\.(sh|py)' .kiro/steering .kiro/skills | sort -u \
  | while read -r p; do [ -e "$p" ] || echo "MISSING-SCRIPT   $p"; done
grep -rhoE '\.github/workflows/[A-Za-z0-9_.-]+\.yml' .kiro/steering .kiro/skills | sort -u \
  | while read -r p; do [ -e "$p" ] || echo "MISSING-WORKFLOW $p"; done
grep -rhoE '\.kiro/[A-Za-z0-9_./-]+\.md' .kiro/steering .kiro/skills .clinerules | sort -u \
  | while read -r p; do [ -e "$p" ] || echo "DANGLING-REF     $p"; done
# A required-check context named by a ruleset must be produced by a workflow that exists.
grep -rhoE '"context": "[^"]+"' .github/rulesets/*.json | sed 's/.*: "//;s/"$//' | sort -u
```

Record each finding as **correctness** (the file does not load, or it names something that no
longer exists — blocks, because it misleads every turn) vs **cosmetic**.

#### 9b. Relevance — still true, still needed, and not living in two homes?

Steering's own rule is *facts live in exactly one place*. A second copy is a future contradiction
waiting to happen:

```bash
# The same section topic in 2+ files is the classic two-homes violation (pointer vs restatement).
grep -rh '^## ' .kiro/steering/*.md | sort | uniq -c | sort -rn | awk '$1 > 1'

# Superseded prose: features the code has retired but the file still describes.
grep -rn 'TODO\|deprecated\|no longer\|obsolete\|placeholder' .kiro/steering .kiro/skills
```

For each file decide: **keep** / **trim to a pointer** (the fact belongs in another file) /
**merge** into a sibling / **retire** (its topic no longer exists). An `auto` file rides on every
turn, so relevance there is a token cost, not a tidiness preference. An orphan skill (one that
`.clinerules` never lists, or a `.clinerules` skill with no file) is a relevance defect.

#### 9c. Compactness — the 100-line ceiling

**Every steering and skills file is capped at 100 lines.** These files are written for the AI tooling
as the prime audience; the context window is the budget. A longer file is, almost by definition,
restating a fact that belongs elsewhere, carrying human-oriented narrative, or owning two topics.

```bash
# Over-budget files — the ceiling is a HARD 100 lines. Worst offenders first.
wc -l .kiro/steering/*.md .kiro/skills/*.md | sort -rn | awk '$1 > 100 && $2 != "total"'
```

Triage every over-budget file, in this order:

1. **Split by topic** — a file owning two topics becomes two prefixed files, both under the ceiling.
2. **Extract to the one home** — a section restating another file's fact becomes a one-line pointer
   (`→ <nd-other-file>.md`), never a summary.
3. **Cut human narrative** — rationale essays, history, motivation, worked examples the agent does
   not act on. Keep the rule, the command, the table, the path.
4. **Densify** — fold duplicate bullets, drop repeated context, prefer a table row to a paragraph.

Record per file: mode, current line count, target ≤ 100, verdict (keep / split / trim / merge /
retire) and the exact sections to cut or convert into pointers. **Never trim a fact that has no other
home — move it first, then cut.**

---

## Generate the spec

Create a new spec at `.kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-YYYY-MM-DD/`
(today's date — the dated spec folders live under the `code-quality-fixes/` subdirectory).
Conform to Kiro spec conventions: include `requirements.md`, `tasks.md`,
`tasks.meta.json` (seed `{"pbtResults":{},"executionHistory":{}}`), and `.config.kiro`
(`{"specId":"<uuid>","workflowType":"requirements-first","specType":"bugfix"}`).

**requirements.md** — findings with counts:

- File length: N files 500–1000 lines, M files > 1000 (critical), K files > 800 lines, and T
  total lines inside > 500-line files — all four split by plane (backend/sam/frontend). Report
  the mid-band numbers alongside the headline count so reduction is measurable, not just the
  > 1000-line tail.
- Dead code: N items (with confidence).
- Duplicate code: N patterns and their repeat counts + locations.
- Framework/reusable-code bypasses: N sites re-implementing a shared building block, by plane (backend/sam/frontend), with the block each should adopt (incl. SAM handler→repository DynamoDB-boundary violations).
- SAM data-shape boundary leaks (steering 39): N sites where raw record shape crosses the repository boundary — raw-shape keys (`field_overlay` / `overrides` / `fixed_overrides` / dotted `{group}.{key}`) in a domain/response/DTO, a repository `get_raw_*`/`*_overlay` accessor on a cross-boundary path, or a frontend reconstructing storage identity instead of using the resolved view. Record each with the resolved-view it should use instead. (This is the class behind the Members field-config drift — see `root-cause-analysis.md`.)
- SAM foolproof-CRUD violations (ADR 0009 / steering 39 / spec `03 - config-fields-foolproof-crud`): N sites that can corrupt a `config#*` record — a raw `put_item`/`update_item`/`delete_item` on the governance table OUTSIDE the sanctioned Change-Op write repository, a handler/domain assembling a WHOLE `functional_groups`/overlay object (whole-record replace), or a frontend writing the whole `field_overlay` instead of a per-identity Change-Op. These are HIGH-priority CORRECTNESS findings (the partial-overlay-overwrites-full-record defect, proven 3× — `root-cause-analysis.md`), not style. Record each with the Change-Op it should use instead.
- Type safety: N issues, by plane (backend/sam missing type hints, frontend `any`).
- Mobile compliance: N not mobile-optimized (plus M explicitly exempt, listed separately).
- Missing tests: N source files with no paired test, by plane (backend/sam/frontend) and by risk tier (plus M test-exempt, listed separately).
- Stale documentation: N outdated files.
- Steering & skills health (`.kiro/steering/**`, `.kiro/skills/**`): N correctness defects (front-matter that does not parse, an illegal/missing `inclusion` value, `fileMatch` without a `fileMatchPattern`, a named script/workflow/path/ruleset context that no longer exists, or a mode disagreement between the file itself / `00-index.md` / `.clinerules`), M relevance issues (one section topic duplicated across files = two homes, superseded prose, an orphan skill), K files over the **100-line ceiling** (each with its line count and a split/trim plan) — each recorded with a verdict (keep / trim to pointer / merge / retire).

**tasks.md** — improvement tasks grouped by priority. Each task: file path(s), specific
action, estimated effort (S ≤ 30 min / M ≤ 2 h / L > 2 h), and a verification note.

1. **High** — duplicate-code consolidation and framework-bypass migrations with broad reach
   (a repeated pattern in many files; a bypass of the DB/auth/service layer that carries
   security or consistency risk); dead-code removal that shrinks the surface materially.
2. **Medium** — files > 1000 lines split into cohesive modules; remaining framework
   bypasses; type-safety gaps in service/route layers.
3. **Low** — files 500–1000 lines refactored opportunistically; minor `any`/type-hint
   gaps; stale documentation.

Mobile-compliance violations are prioritized by user impact: **High** for unusable-on-mobile
(horizontal overflow, tap targets too small, no responsive layout on primary flows),
**Medium** for degraded-but-usable, **Low** for cosmetic issues on secondary/admin-only screens.

Missing-test tasks are prioritized by risk: **High** for untested auth / DB / money /
tenant-scoping logic and API route / Lambda handlers, **Medium** for untested services, hooks,
and non-trivial components, **Low** for simple utils / leaf presentational components. Each task
names the source file, the sibling test file to extend (or the new test path to create), and the
behavior/branches that most need coverage.

Steering/skills tasks are prioritized by blast radius: **High** for correctness (a file that never
loads, or one that names a script / workflow / ruleset context that no longer exists — it misleads
every future change and fails silently at runtime), **Medium** for relevance (two homes for one
fact, superseded prose, an orphan skill), **Medium** for over-budget trims — these files are the always-on token budget, and splitting one is a
structural change, not a cosmetic edit. Each
task names the file, the exact section or line, and the fix (e.g. "restore the `---` front-matter
opener so the file loads at all", "convert §x into a pointer to `43-cicd-deploys.md`").

Do NOT fix the issues in this pass — only generate the spec with the analysis and task list.

## Compare with the previous run

Check `.kiro/specs/code-quality-maintenance/code-quality-fixes/` for the most
recent previous `code-quality-fixes-YYYY-MM-DD/`. If one exists:

1. Are the counts going down (fewer duplicates, smaller files, fewer bypasses)?
2. Flag **recurring** items that were meant to be fixed last cycle but reappear.
3. Flag **new** debt introduced since (a fresh > 1000-line file, a new framework bypass).
4. Add a "Lessons / Recurring Issues" section to requirements.md.

---

## Terminal Rules

**All terminal commands must use bash/Linux syntax.** (Full rules: steering `41-shell-environment.md`.)

- Workspace runs on WSL Ubuntu at `/home/peter/projects/myAdmin`; use `cat`, `grep`, `wc -l`,
  `head`, `tail`, `sed`, `find`, `sort`, `uniq`.
- Limit output with `2>&1 | head -N` / `tail -N`; never use PowerShell cmdlets or Windows paths.
- Empty output does not mean failure — judge by the in-band `<<<DONE marker=$?>>>` marker; if
  output is swallowed, redirect to a file under `.agent-output/` and read that.

---

## Principles when executing the generated tasks

### 1. Reuse before rewrite

Before adding a helper/component, check whether one already exists (steering
`37-shared-building-blocks.md`; grep the services/hooks/utils). Prefer adopting the shared
building block over introducing a parallel implementation — the point of this task is to
REDUCE code, not add more.

### 1a. Keep raw store shape inside the repository (SAM plane)

A store's raw record shape and its client belong to ONE repository (steering
`39-backend-data-access-sam-dynamodb.md`). When fixing a data-shape boundary leak, move the
logical→physical translation INTO the repository: it returns a RESOLVED domain view for reads and
accepts a write by DOMAIN IDENTITY (field `key` + the change), deciding placement itself. Do not
"fix" a leak by reshaping it in the handler/frontend — remove the raw shape from the boundary
entirely. Prove the round-trip against a REAL record (e.g. the `h-dcn` `config#fields` row), not a
hand-built fixture (spec 11: *trust runs, not inference*). This is the exact fix the Members
field-config drift needs.

### 2. Consolidate duplicates into ONE home

When collapsing repeated logic, move it to a single shared function/module and update every
call site in the same change. Do not leave a half-migrated split where some callers use the
new helper and others keep the copy.

### 3. Verify a symbol is truly dead before deleting

Vulture ≥ 80 is high-signal, but confirm the symbol is not referenced dynamically
(`getattr`, string dispatch, route/blueprint registration, a template, an entry-point)
before removing. Prefer deletion over commenting-out.

### 4. Split large files along cohesion seams

When splitting a > 1000-line file, extract cohesive units (one concern per module), keep the
public import surface stable (re-export from the original module path if others import it),
and change behavior in zero places — this is a structural refactor, not a rewrite.

### 5. A behavior change drags its tests along

If any reduction/refactor changes observable behavior, update the paired test(s) in the same
change (steering "Change-With-Tests Contract" in `30-backend-api-flask-mysql.md` /
`32-frontend-ui.md`). A pure move/rename with no behavior change needs no test change, but
run the affected tests to confirm.

### 6. Mobile-first is the default

Every UI-rendering/interaction/layout component must be mobile-optimized unless explicitly
marked exempt (`// mobile-exempt: <reason>`, `data-mobile-exempt`, or a documented list).
Use responsive units/breakpoints, ≥ 44x44px tap targets, a mobile fallback for wide
tables/grids, and a tap equivalent for any hover-only interaction. Record exemptions with a
reason — never silently skip.
