#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
VENV_DIR="$BACKEND_DIR/venv"
PIDS=()
stop_services() {
  trap - EXIT INT TERM
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  for pid in "${PIDS[@]}"; do wait "$pid" 2>/dev/null || true; done
}
trap stop_services EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
command -v python3 >/dev/null || { echo 'Python 3.11+ is required.'; exit 1; }
command -v node >/dev/null || { echo 'Node.js 18+ is required.'; exit 1; }
command -v npm >/dev/null || { echo 'npm is required.'; exit 1; }
[[ -f "$BACKEND_DIR/.env" ]] || cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
[[ -x "$VENV_DIR/bin/python" ]] || python3 -m venv "$VENV_DIR"
mkdir -p "$ROOT_DIR/.runtime"
# Avoid network access on subsequent runs unless requirements changed.
DEPS_HASH=$(cat "$BACKEND_DIR/requirements.txt" "$BACKEND_DIR/requirements-local.txt" | sha256sum | cut -d ' ' -f 1)
if [[ ! -f "$VENV_DIR/.dependencies" ]] || [[ "$(cat "$VENV_DIR/.dependencies")" != "$DEPS_HASH" ]]; then
  "$VENV_DIR/bin/python" -m pip install --disable-pip-version-check --no-cache-dir -r "$BACKEND_DIR/requirements.txt" -r "$BACKEND_DIR/requirements-local.txt"
  echo "$DEPS_HASH" > "$VENV_DIR/.dependencies"
fi
if [[ ! -d "$ROOT_DIR/frontend/hr-portal/node_modules" ]]; then
  (cd "$ROOT_DIR/frontend/hr-portal" && npm ci)
fi
cd "$BACKEND_DIR"
# Read only the needed non-secret settings, without sourcing .env as shell code.
mapfile -t PORTS < <("$VENV_DIR/bin/python" - <<'PY'
from app.config import settings
print(settings.api_port)
print(settings.frontend_port)
PY
)
API_PORT="${PORTS[0]}"
FRONTEND_PORT="${PORTS[1]}"
"$VENV_DIR/bin/python" - <<'PY'
import socket
from app.config import settings
for port in (settings.api_port, settings.frontend_port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(('127.0.0.1', port))
        except OSError:
            raise SystemExit(f'Port {port} is occupied. Stop the previous app, or change API_PORT/FRONTEND_PORT in backend/.env.')
PY
"$VENV_DIR/bin/python" prepare_speech.py
"$VENV_DIR/bin/python" prepare_vision.py
if grep -q '^DATABASE_URL=postgresql' .env; then
  command -v docker >/dev/null || { echo 'Install Docker or set DATABASE_URL=sqlite:///./dev.db in backend/.env'; exit 1; }
  (cd "$ROOT_DIR" && docker compose up -d postgres)
fi
"$VENV_DIR/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" > "$ROOT_DIR/.runtime/backend.log" 2>&1 &
PIDS+=("$!")
(cd "$ROOT_DIR/frontend/hr-portal" && VITE_API_URL="http://localhost:$API_PORT" exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort) > "$ROOT_DIR/.runtime/frontend.log" 2>&1 &
PIDS+=("$!")
"$VENV_DIR/bin/python" - <<'PY'
import time
import urllib.request
from app.config import settings
for port in (settings.api_port, settings.frontend_port):
    for attempt in range(60):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/', timeout=1) as response:
                if response.status == 200:
                    break
        except OSError:
            pass
        time.sleep(.5)
    else:
        raise SystemExit(f'Service on port {port} did not start. Check .runtime logs.')
print('Speech: Sarvam first when configured; local Whisper + Piper otherwise.')
if not settings.llm_api_key and not settings.fallback_api_key:
    print('Add LLM_API_KEY to backend/.env for AI questions and coaching.')
PY
echo "Student app: http://localhost:$FRONTEND_PORT"
echo "Backend API: http://localhost:$API_PORT/docs"
echo "Logs: $ROOT_DIR/.runtime"
echo 'Press Ctrl+C to stop all services.'
wait -n "${PIDS[@]}"
