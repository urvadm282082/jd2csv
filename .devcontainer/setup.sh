#!/usr/bin/env bash
# Installs everything jd2csv needs. Safe to re-run.
# Some Codespaces cannot reach PyPI (pypi.org times out); then the packages come from the repo's
# "wheelhouse" release, which the "Build wheelhouse" GitHub Action prepares.
set -u
cd "$(dirname "$0")/.."
export PIP_DEFAULT_TIMEOUT=30 PIP_RETRIES=3 PIP_DISABLE_PIP_VERSION_CHECK=1
SPACY_URL="en_core_web_sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"

echo "== [1/3] Tesseract OCR (for scanned PDFs / images)"
if ! command -v tesseract >/dev/null 2>&1; then
  sudo apt-get update -y || echo "apt-get update reported errors - continuing"
  sudo apt-get install -y --no-install-recommends tesseract-ocr \
    || echo "WARNING: tesseract not installed - text PDFs/DOCX still work, scans will not be OCR'd"
fi

from_pypi() {
  for i in 1 2 3; do
    pip install -e '.[dev,app]' "$SPACY_URL" && return 0
    echo "pip install failed (attempt $i/3) - retrying in 10s"; sleep 10
  done
  return 1
}

download_wheelhouse() {
  # gh if present; otherwise the GitHub API with the Codespace's own token ($GITHUB_TOKEN)
  if command -v gh >/dev/null 2>&1; then
    gh release download wheelhouse -p wheelhouse.tar.gz -D /tmp/jd2csv-wh --clobber && return 0
  fi
  local repo="${GITHUB_REPOSITORY:-$(git remote get-url origin | sed -E 's#\.git$##; s#.*github\.com[:/]##')}"
  local auth=()
  [ -n "${GITHUB_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $GITHUB_TOKEN")
  local url
  url=$(curl -fsSL "${auth[@]}" "https://api.github.com/repos/$repo/releases/tags/wheelhouse" \
        | python3 -c "import sys,json; print([a['url'] for a in json.load(sys.stdin)['assets'] if a['name']=='wheelhouse.tar.gz'][0])") \
    || return 1
  echo "Downloading $url"
  curl -fL --retry 3 "${auth[@]}" -H "Accept: application/octet-stream" -o /tmp/jd2csv-wh/wheelhouse.tar.gz "$url"
}

from_wheelhouse() {
  echo "Installing from the repo's prebuilt wheelhouse (no PyPI needed)..."
  rm -rf /tmp/jd2csv-wh && mkdir -p /tmp/jd2csv-wh
  download_wheelhouse || {
    echo "ERROR: could not download the wheelhouse. Run the 'Build wheelhouse' workflow in the Actions tab, then re-run:"
    echo "       bash .devcontainer/setup.sh"
    return 1
  }
  tar xzf /tmp/jd2csv-wh/wheelhouse.tar.gz -C /tmp/jd2csv-wh
  pip install --no-index --find-links /tmp/jd2csv-wh/wheelhouse -e '.[dev,app]' en_core_web_sm
}

echo "== [2/3] Python packages"
if curl -4 -s -o /dev/null -m 8 https://pypi.org/simple/pip/; then
  from_pypi || from_wheelhouse || exit 1
else
  echo "PyPI is not reachable from this Codespace."
  from_wheelhouse || exit 1
fi

echo "== [3/3] Check"
python -c "import jd2csv, streamlit, en_core_web_sm; print('jd2csv setup OK')"
