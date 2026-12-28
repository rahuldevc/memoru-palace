#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"

if command -v python3.11 >/dev/null 2>&1; then
  exec python3.11 setup_venv.py "$@"
fi

echo "Python 3.11 was not found. Install it, then run: python3.11 setup_venv.py" >&2
exit 1
