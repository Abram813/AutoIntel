#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"
REPO="https://github.com/Abram813/AutoIntel.git"
if [[ "$(git remote get-url origin)" != "$REPO" ]]; then echo "Unexpected Git remote. Stop."; exit 1; fi
if [[ "$(git branch --show-current)" != "main" ]]; then echo "Switch to main first."; exit 1; fi
if [[ -n "$(git status --porcelain)" ]]; then echo "Uncommitted changes; review and commit intentionally before publishing."; exit 1; fi
if [[ ! -f artifacts/market-snapshot.tar.gz ]]; then echo "Release snapshot missing. Stop."; exit 1; fi
if git ls-files | grep -Eq '(^data/raw/[^.]|\.csv$|(^|/)\.env$)'; then echo "Raw data or local environment file found in tracked paths. Stop."; exit 1; fi
echo "Publishing the reviewed local main history to Abram813/AutoIntel..."
git push -u origin main
echo "Remote main: $(git ls-remote origin refs/heads/main | cut -f1)"
echo "Checking the active Render workspace for an existing AutoIntel service..."
if ! command -v render >/dev/null; then echo "Render CLI not installed. Connect the repository from Render Dashboard using the provided blueprint."; exit 0; fi
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
render services --output json > "$tmp"
decision="$(python3 - "$tmp" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
def objects(x):
    if isinstance(x,dict):
        if "name" in x and "id" in x:yield x
        for v in x.values():yield from objects(v)
    elif isinstance(x,list):
        for v in x:yield from objects(v)
for s in objects(data):
    repo=str(s.get("repo",s.get("repository",""))).lower().removesuffix(".git").rstrip("/")
    if repo.endswith("/abram813/autointel"):
        if s.get("branch")=="main":print("existing:"+str(s.get("id")));break
        print("conflict");break
    if s.get("name")=="autointel-abram":print("conflict");break
else:print("create")
PY
)"
case "$decision" in
  existing:*) echo "Existing service found: ${decision#existing:}. Main should auto-deploy. Confirm branch and auto-deploy in Dashboard.";;
  conflict) echo "A conflicting service exists. Review in Render Dashboard; no duplicate was created."; exit 1;;
  create)
    echo "Creating a FREE Docker web service linked to main (no paid resources)."
    render services create --name autointel-abram --type web_service --runtime docker --repo "https://github.com/Abram813/AutoIntel" --branch main --plan free --region oregon --health-check-path /api/health --auto-deploy --output json
    echo "Creation is not proof of a successful deploy. Check the service logs and verify /api/health."
    ;;
  *) echo "Unexpected Render workspace response; stop."; exit 1;;
esac
echo "View Render Dashboard: https://dashboard.render.com/"
