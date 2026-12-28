#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ] || [ ! -d "frontend/node_modules/next" ] \
  || ! .venv/bin/python -c "import docx, pptx, reportlab" >/dev/null 2>&1; then
  sh ./setup.sh
fi

npm --prefix frontend run dev &
WEB_PID=$!
cleanup() { kill "$WEB_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

.venv/bin/python run.py "$@"
