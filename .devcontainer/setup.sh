#!/usr/bin/env bash
# Installs everything jd2csv needs. Safe to re-run; retries on network timeouts.
set -u
cd "$(dirname "$0")/.."
export PIP_DEFAULT_TIMEOUT=60 PIP_RETRIES=10 PIP_DISABLE_PIP_VERSION_CHECK=1

echo "== [1/3] Tesseract OCR (for scanned PDFs / images)"
if ! command -v tesseract >/dev/null 2>&1; then
  sudo apt-get update -y || echo "apt-get update reported errors - continuing"
  sudo apt-get install -y --no-install-recommends tesseract-ocr \
    || echo "WARNING: tesseract not installed - text PDFs/DOCX still work, scans will not be OCR'd"
fi

echo "== [2/3] Python packages"
ok=0
for i in 1 2 3 4 5; do
  if pip install -e '.[dev,app]'; then ok=1; break; fi
  echo "pip install failed (attempt $i/5) - retrying in 15s"; sleep 15
done
[ "$ok" = 1 ] || { echo "ERROR: could not install Python packages. Run: bash .devcontainer/setup.sh"; exit 1; }

echo "== [3/3] spaCy English model"
if ! python -c "import en_core_web_sm" 2>/dev/null; then
  for i in 1 2 3; do python -m spacy download en_core_web_sm && break; sleep 15; done
fi

python -c "import jd2csv, streamlit; print('jd2csv setup OK')"
