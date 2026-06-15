#!/usr/bin/env bash
# Boots the FastAPI backend (:8000) and the Vite dev server (:5173) in
# parallel. Press Ctrl-C once to stop both.
#
# Prerequisites (one-time):
#   • PostgreSQL reachable at localhost:5432, database "transactions" created:
#       psql -U postgres -c "CREATE DATABASE transactions;"
#   • pip install -r requirements.txt
#   • cd frontend && npm install
#   • Optional: load an initial dataset:
#       python main.py --postgres
#     (you can also do this from the UI via the "Generate data" button)
#
# After boot:
#   Frontend  → http://localhost:5173
#   Backend   → http://localhost:8000
#   API docs  → http://localhost:8000/docs

set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

cleanup() {
  trap - EXIT
  [[ -n "${BACK_PID:-}"  ]] && kill "$BACK_PID"  2>/dev/null || true
  [[ -n "${FRONT_PID:-}" ]] && kill "$FRONT_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "→ starting FastAPI on :$BACKEND_PORT"
uvicorn backend.main:app --reload --host 127.0.0.1 --port "$BACKEND_PORT" &
BACK_PID=$!

if [[ ! -d "$HERE/frontend/node_modules" ]]; then
  echo "→ installing frontend deps (first run)"
  ( cd "$HERE/frontend" && npm install --no-audit --no-fund )
fi

echo "→ starting Vite dev server on :$FRONTEND_PORT"
( cd "$HERE/frontend" && npm run dev -- --port "$FRONTEND_PORT" ) &
FRONT_PID=$!

echo
echo "Frontend  → http://localhost:$FRONTEND_PORT"
echo "Backend   → http://localhost:$BACKEND_PORT"
echo "API docs  → http://localhost:$BACKEND_PORT/docs"
echo
wait
