#!/usr/bin/env bash
# Starts the jd2csv web app on port 8501. Installs first if the setup step did not finish.
cd "$(dirname "$0")/.."
if ! python -c "import jd2csv, streamlit" 2>/dev/null; then
  echo "jd2csv is not installed yet - running setup first (2-4 minutes)..."
  bash .devcontainer/setup.sh || exit 1
fi
pkill -f "streamlit run app/streamlit_app.py" 2>/dev/null
echo "Starting the jd2csv app: open the 'Ports' tab -> port 8501 (globe icon) if no preview opens."
exec python -m streamlit run app/streamlit_app.py --server.headless true --server.address 0.0.0.0 --server.port 8501 \
  --server.enableCORS false --server.enableXsrfProtection false
