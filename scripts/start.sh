#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
if [[ $# != 1 || "$1" != --demo ]]; then
  printf 'Usage: bash scripts/start.sh --demo\n' >&2
  exit 2
fi

export UV_CACHE_DIR="${UV_CACHE_DIR:-$PWD/.uv-cache}"
export UV_OFFLINE="${UV_OFFLINE:-1}"
export MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 DO_NOT_TRACK=1
export PARIKSHAK_DEMO_DIR="${PARIKSHAK_DEMO_DIR:-$PWD/data/demo}"
api_port="${PARIKSHAK_API_PORT:-8000}"
ui_port="${PARIKSHAK_UI_PORT:-5173}"
export PARIKSHAK_ORIGINS="http://127.0.0.1:$ui_port,http://localhost:$ui_port"
export VITE_API_URL="http://127.0.0.1:$api_port/api/v1"
uv run --locked python -m parikshakai.demo --output "$PARIKSHAK_DEMO_DIR"
uv run --locked uvicorn parikshakai.api.app:create_app --factory --host 127.0.0.1 --port "$api_port" &
api_pid=$!
(cd frontend && exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --strictPort --port "$ui_port") &
ui_pid=$!
trap 'kill "$api_pid" "$ui_pid" 2>/dev/null || true; wait "$api_pid" "$ui_pid" 2>/dev/null || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
wait -n "$api_pid" "$ui_pid"
