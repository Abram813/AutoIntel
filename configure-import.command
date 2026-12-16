#!/bin/zsh
set -e
cd "$(dirname "$0")"
if [[ -n "${AUTOINTEL_PYTHON:-}" ]]; then PY="$AUTOINTEL_PYTHON"
elif [[ -x .venv/bin/python ]]; then PY=.venv/bin/python
else PY=python3
fi
exec "$PY" -m scripts.configure_import
