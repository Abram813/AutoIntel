#!/bin/zsh
set -e
cd "$(dirname "$0")"
# Load locally configured environment variables (never committed).
if [[ -f .env ]]; then set -a; source .env; set +a; fi
if [[ -n "${AUTOINTEL_PYTHON:-}" ]]; then PY="$AUTOINTEL_PYTHON"
elif [[ -x ".venv/bin/python" ]]; then PY=".venv/bin/python"
elif python3 -c 'import sklearn,pandas,uvicorn,starlette,pydantic' >/dev/null 2>&1; then PY=python3
elif [[ -x "../f1-telemetry-dashboard/.venv/bin/python" ]]; then
  PY="../f1-telemetry-dashboard/.venv/bin/python"; echo "Using existing local Python environment (read-only)."
else
  echo "Install AutoIntel dependencies first: python3 -m venv .venv && .venv/bin/python -m pip install -r requirements-runtime.txt"; exit 1
fi
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2
if [[ ! -f data/processed/market.sqlite ]]; then "$PY" -m scripts.snapshot restore; fi
if [[ ! -d node_modules ]]; then npm ci --no-audit --no-fund; fi
npm run build
echo "Opening AutoIntel at http://127.0.0.1:${PORT:-8010}"
echo "Press Ctrl+C to stop."
exec "$PY" -m uvicorn autointel.api:app --host 127.0.0.1 --port "${PORT:-8010}"
