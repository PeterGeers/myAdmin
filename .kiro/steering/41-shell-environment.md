---
inclusion: auto
---

# Shell Environment

Workspace: `/home/peter/projects/myAdmin` on **WSL Ubuntu** (shown as `\\wsl.localhost\Ubuntu\...` in
the editor, bash on Linux in the terminal).

## Path forms — do not cross them

- **File / read / list / validate tools** need the UNC path:
  `\\wsl.localhost\Ubuntu\home\peter\projects\myAdmin\...`
- **bash / terminal** needs the POSIX path: `/home/peter/projects/myAdmin/...`

Crossing fails (a POSIX path handed to a file tool will not resolve; a UNC path to bash breaks). If a
validator emits per-character "policy" noise on a UNC path, that is the artifact, not a defect.

## Shell rules

- **bash/Linux commands only** (`wc -l`, `cat`, `grep`, `find`). Never `wsl -d Ubuntu`, PowerShell
  cmdlets, `Get-Content`, `Measure-Object`, or Windows cmd.
- Working dir `/home/peter/projects/myAdmin`; **never use a `cwd` parameter** (it emits Windows
  backslash paths) — inline `cd /home/peter/projects/myAdmin && <cmd>`.
- venv: `backend/.venv` (`source backend/.venv/bin/activate`).
- **Empty output does NOT mean failure, nor that the command stopped** — judge by an in-band
  `<<<DONE marker=$?>>>`. Do not blindly re-run a mutating command. If output is swallowed, redirect to
  `.agent-output/` and read the file.
- **Long-running processes** (dev servers, `sam local`, `docker compose up`, watchers) run in the
  BACKGROUND, never a blocking call (`42-local-dynamodb-testing.md`).

## Common patterns

```bash
wc -l backend/src/services/some_file.py
cd backend && source .venv/bin/activate && pytest tests/unit/test_x.py -v
cd backend && source .venv/bin/activate && python src/script.py
```

## Database connections (local Docker vs Railway) → `#database` skill

Connection facts live ONLY in `.kiro/skills/database.md` (hosts, ports, the APP_ENV +
resolved-DB-target model on schema `finance`, the migration runner) — load it for any DB task. Enough
to know when: local dev targets Docker MySQL via `DB_*` in `.env` (never repoint those); Railway ops
facts live in `.env` under `RAILWAY_DB_*` (gitignored; the proxy host/port rotates). Run anything
against Railway via the wrapper, which maps `RAILWAY_DB_*` → `DB_*` for one command:

```bash
PYTHONPATH=backend/src backend/scripts/railway-db.sh python <script.py>
```

## AWS CLI on this WSL setup

The terminal integration **always reports `Exit Code: -1`**, even on success. Judge by stdout/stderr
plus your own marker: append `; printf '\n<<<DONE marker=%s>>>\n' "$?"` (marker=0 = success). Use
`aws ... --output json --no-cli-pager`. Identity check:
`env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN aws sts get-caller-identity
--profile nonprofit-deploy --region eu-west-1 --output json` must print `506221081911`.

## Pagers are disabled globally

`~/.bashrc` exports `PAGER=cat`, `GIT_PAGER=cat`, `AWS_PAGER=""`; `~/.aws/config` sets `cli_pager =`
for every profile. A pager (`less`/`more`) HANGS this terminal at `HELP -- Press RETURN`, hijacking every
later command. New AWS profile → `aws configure set cli_pager "" --profile <name>`.

## AWS accounts & credentials

- Cognito/identity: profile `personal`, account `344561557829`, `eu-west-1`.
- Infra/data (DynamoDB/API GW/Lambda): profile `nonprofit-deploy`, account `506221081911`.
- **The split is not clean yet:** myAdmin's *own* legacy generic services (S3 `myadmin-shared-production`,
  DynamoDB `myadmin-landing-pages`/`Parameters`, the SNS notification topics, Route53 `jabaki.nl`) still
  live in `personal`; moving them is roadmap **S6**. Full verified inventory → `23-aws-accounts.md`.
- Since the 2026-10-12 `load_dotenv` bugfix, committed env files carry **no** AWS keys — they keep
  `AWS_REGION` (and `backend/.env` keeps `AWS_ENDPOINT_URL_DYNAMODB` for the local emulator).
  Credentials resolve from profiles / Railway. **Caveat:** boto3 ranks static env keys ABOVE
  `AWS_PROFILE`, so a shell that once `source`d keys can silently run against the WRONG account
  (`ResourceNotFoundException` on `sam-members`, `governance_projection`); a stray
  `AWS_ENDPOINT_URL_DYNAMODB` redirects DynamoDB to the emulator. The `env -u ...` strip above is a
  valid belt-and-suspenders. Full account/pool facts → `23-aws-accounts.md`.

## Task output & log files

Reading a file is gated, so prefer **streaming stdout** over a log-file round-trip (most verification
needs no file). When scratch is needed, write under the repo-root `.agent-output/` (git-ignored; resolve
it against the repo root, never the cwd — a relative path from `backend/` lands in the wrong place).
Keep approvals meaningful for `.env`, credential stores, keys and `**/*secret*` / `**/*credential*`.
