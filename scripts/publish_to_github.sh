#!/usr/bin/env bash
# Publish this repo to GitHub in one step.
#   1. Create an EMPTY repo on github.com (no README, no license), e.g. yourname/jd2csv
#   2. Run:  bash scripts/publish_to_github.sh yourname/jd2csv
set -euo pipefail
REPO="${1:?usage: bash scripts/publish_to_github.sh OWNER/REPO}"
cd "$(dirname "$0")/.."

# point the README badges and links at your repo
if grep -q "OWNER/REPO" README.md; then
  sed -i.bak "s#OWNER/REPO#${REPO}#g; s#cd REPO#cd ${REPO#*/}#g" README.md && rm -f README.md.bak
  git add README.md
  git commit -q -m "Point README badges at ${REPO}" || true
fi

git remote remove origin 2>/dev/null || true
git remote add origin "https://github.com/${REPO}.git"
git branch -M main
git push -u origin main

echo
echo "Done. Next:"
echo "  * Actions:    https://github.com/${REPO}/actions   (CI and 'Convert JDs' start automatically)"
echo "  * If 'Convert JDs' cannot push: Settings -> Actions -> General -> Workflow permissions -> Read and write"
echo "  * Web app:    https://codespaces.new/${REPO}"
