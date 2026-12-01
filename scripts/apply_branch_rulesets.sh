#!/usr/bin/env bash
# Apply the COMMITTED branch rulesets (.github/rulesets/*.json) to GitHub.
#
# The committed JSON is the source of truth (steering 43-cicd-deploys.md); this is the
# one command that makes GitHub match it, replacing click-ops in the repository
# settings UI. It is OWNER-RUN, for the same reason `terraform apply` is: it changes
# the guard-rails that protect `main` (a production deploy branch).
#
# Every file carries `id` (the ruleset to update) and `_`-prefixed provenance keys that
# are NOT part of the API payload, so the body is stripped before the PUT.
#
# Usage:
#   scripts/apply_branch_rulesets.sh                 # apply every committed ruleset
#   scripts/apply_branch_rulesets.sh --dry-run       # print the payloads, change nothing
#   scripts/apply_branch_rulesets.sh release-main.json
#   scripts/apply_branch_rulesets.sh --repo OWNER/NAME --yes --no-verify
#
# Exit 0 = GitHub now matches the committed config (verified), 1 = failure.
set -euo pipefail

REPO="PeterGeers/myAdmin"
RULESET_DIR=".github/rulesets"
DRY_RUN=0
ASSUME_YES=0
VERIFY=1
FILES=()

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    --no-verify) VERIFY=0; shift ;;
    --repo) REPO="${2:?--repo needs OWNER/NAME}"; shift 2 ;;
    --ruleset-dir) RULESET_DIR="${2:?--ruleset-dir needs a path}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
    *) FILES+=("$1"); shift ;;
  esac
done

command -v gh >/dev/null || { echo "ERROR: gh CLI not found on PATH" >&2; exit 1; }

if [[ ${#FILES[@]} -eq 0 ]]; then
  while IFS= read -r path; do FILES+=("$path"); done < <(find "$RULESET_DIR" -maxdepth 1 -name '*.json' | sort)
fi
[[ ${#FILES[@]} -gt 0 ]] || { echo "ERROR: no ruleset files found in $RULESET_DIR" >&2; exit 1; }

if [[ $DRY_RUN -eq 1 ]]; then
  echo "DRY RUN — GitHub is NOT modified. Repo: $REPO"
else
  echo "About to PUT ${#FILES[@]} ruleset(s) to $REPO."
  echo "This CHANGES the branch guard-rails for main/test (repo admin required)."
  if [[ $ASSUME_YES -eq 0 ]]; then
    read -r -p "Continue? [y/N] " answer
    [[ "$answer" == "y" || "$answer" == "Y" ]] || { echo "Aborted."; exit 1; }
  fi
fi

for file in "${FILES[@]}"; do
  [[ -f "$file" ]] || { echo "ERROR: missing ruleset file: $file" >&2; exit 1; }
  id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["id"])' "$file")
  body=$(mktemp)
  trap 'rm -f "$body"' EXIT
  # Strip provenance (`_*`) and the read-only `id` (it belongs in the URL, not the body).
  python3 - "$file" >"$body" <<'PY'
import json, sys
payload = json.load(open(sys.argv[1], encoding="utf-8"))
body = {k: v for k, v in payload.items() if not k.startswith("_") and k != "id"}
json.dump(body, sys.stdout)
PY

  if [[ $DRY_RUN -eq 1 ]]; then
    printf '\n=== %s (id %s) -> PUT repos/%s/rulesets/%s\n' "$file" "$id" "$REPO" "$id"
    python3 -m json.tool "$body"
    continue
  fi

  echo "Applying $file (ruleset $id) ..."
  gh api -X PUT "repos/$REPO/rulesets/$id" --input "$body" >/dev/null
  rm -f "$body"
  echo "  done."
done

if [[ $DRY_RUN -eq 1 ]]; then
  printf '\nDry run complete. Nothing changed.\n'
  exit 0
fi

if [[ $VERIFY -eq 1 ]]; then
  printf '\nVerifying GitHub against the committed config ...\n'
  python3 scripts/check_branch_rulesets.py --strict --repo "$REPO"
fi

echo "OK: committed branch rulesets applied."
