#!/bin/zsh
# Forge CAD local stack launcher.
# Usage: ./start-stack.sh          (simulated Fusion)
#        LIVE_FUSION=1 ./start-stack.sh   (live Fusion 360 via the add-in)
set -e

ROOT="/Users/minhazulislam/Documents/GitHub/Forge CAD"
BACKEND="$ROOT/forge-cad-backend"
PY="$BACKEND/.venv/bin/python"
UI_PORT=5173
API_PORT=8000
IPC_PORT=8787

stop_port() {
  local pids
  pids=$(lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null || true)
  if [ -n "$pids" ]; then kill $pids 2>/dev/null || true; sleep 2; fi
}

stop_port "$UI_PORT"; stop_port "$API_PORT"; stop_port "$IPC_PORT"

export PYTHONPATH="$BACKEND"
if [ "${LIVE_FUSION:-0}" = "1" ]; then
  export FORGE_FUSION_IPC_URL="http://127.0.0.1:$IPC_PORT"
  echo "Live Fusion mode: backend forwards typed commands to the connector."
else
  unset FORGE_FUSION_IPC_URL
  echo "Simulated Fusion mode: receipts are simulated and honestly labeled."
fi

"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" &
"$PY" -m uvicorn app.connector:app --host 127.0.0.1 --port "$IPC_PORT" &
npm run dev --prefix "$ROOT/forge-cad-ui" -- --host 127.0.0.1 --port "$UI_PORT" --strictPort &

sleep 3
curl -sS -o /dev/null -w 'backend   %{http_code}\n' "http://127.0.0.1:$API_PORT/api/v1/health"
curl -sS -o /dev/null -w 'connector %{http_code}\n' "http://127.0.0.1:$IPC_PORT/ipc/v1/status"
curl -sS -o /dev/null -w 'ui        %{http_code}\n' "http://127.0.0.1:$UI_PORT/"
echo "UI: http://127.0.0.1:$UI_PORT/"
wait
