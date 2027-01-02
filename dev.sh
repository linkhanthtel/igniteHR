#!/bin/sh
# Installs what is missing, updates the database and starts both servers.
#   ./dev.sh          start with your own data
#   ./dev.sh --demo   also add a demo company, if the database is empty
set -e
cd "$(dirname "$0")"

if [ ! -x backend/.venv/bin/uvicorn ]; then
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -q -r backend/requirements.txt
fi
[ -d frontend/node_modules ] || (cd frontend && npm install)

(cd backend && .venv/bin/alembic upgrade head)
if [ "$1" = "--demo" ]; then (cd backend && .venv/bin/python -m app.seed) || true; fi

(cd backend && exec .venv/bin/uvicorn app.main:app --reload --reload-dir app --port 8000) &
api=$!
(cd frontend && exec node_modules/.bin/vite) &
web=$!
trap 'trap - EXIT; kill $api $web 2>/dev/null; wait; exit' INT TERM EXIT
wait
