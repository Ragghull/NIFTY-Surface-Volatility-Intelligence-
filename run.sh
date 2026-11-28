#!/usr/bin/env bash
set -e

# ==============================================================================
# NVSI: Neural Volatility Surface Forecaster - Full Pipeline Runner
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/nvsi-project/backend"
FRONTEND_DIR="$SCRIPT_DIR/nvsi-project/frontend"
VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"

echo "======================================================================="
echo "        NVSI: Neural Volatility Surface Forecaster Pipeline            "
echo "======================================================================="

# 1. Ingest Data
echo "[1/4] Ingesting option chain data and constructing surfaces..."
(cd "$BACKEND_DIR" && PYTHONPATH=. "$VENV_PYTHON" main.py ingest --provider synthetic --symbol NIFTY --snapshots 50)

# 2. Train Models (Active Learning & Uniform Baseline)
echo "[2/4] Training Transformer forecaster (Active Learning)..."
(cd "$BACKEND_DIR" && PYTHONPATH=. "$VENV_PYTHON" main.py train --model transformer --mode active --symbol NIFTY)

echo "[2/4] Training Transformer forecaster (Uniform Baseline)..."
(cd "$BACKEND_DIR" && PYTHONPATH=. "$VENV_PYTHON" main.py train --model transformer --mode uniform --symbol NIFTY)

# 3. Start Backend Server in Background
echo "[3/4] Launching FastAPI REST and WebSocket Server on http://127.0.0.1:8000..."
(cd "$BACKEND_DIR" && PYTHONPATH=. "$VENV_PYTHON" main.py serve --host 127.0.0.1 --port 8000) &
BACKEND_PID=$!

cleanup() {
  echo "Terminating servers..."
  kill "$BACKEND_PID" 2>/dev/null || true
  exit 0
}
trap cleanup SIGINT SIGTERM EXIT

sleep 2

# 4. Start Frontend Development Server
echo "[4/4] Launching React Vite Frontend on http://localhost:5173..."
cd "$FRONTEND_DIR" && npm run dev
