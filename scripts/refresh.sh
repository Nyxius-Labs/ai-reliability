#!/usr/bin/env bash
# Daily refresh: fetch status pages, rebuild data.json, commit and push if anything changed.
# Run by cron on the VM (see README). Uses gh as the git credential helper so pushes work unattended.
set -euo pipefail
export PATH=/usr/local/bin:/usr/bin:/bin
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
echo "== $(date -u +%FT%TZ) refresh"
git -c credential.helper='!gh auth git-credential' pull -q --rebase origin main
python3 monitor/build.py --site-out "$REPO/data.json"
python3 monitor/check_site.py > /dev/null
# Push when the incident list changed, or at least once a day so the page shows it is current.
last=$(git log -1 --format=%ct)
if git diff --quiet -- monitor/data/incidents.csv && [ $(( $(date +%s) - last )) -lt 86000 ]; then
  git checkout -q -- data.json monitor/data; echo "no new incidents"; exit 0
fi
git add data.json monitor/data
git commit -q -m "Data refresh $(date -u +%F' '%H:%M)Z"
git -c credential.helper='!gh auth git-credential' push -q origin main
echo "pushed"
