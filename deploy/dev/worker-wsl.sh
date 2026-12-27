#!/usr/bin/env bash
# Development workflow worker inside WSL (M3, decision 0020). Runs workflows the API queues.
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/worker-wsl.sh
# Start api-wsl.sh first: it migrates the database. Approved emails go to the dev test mailbox
# (Mailpit in compose.yaml: docker compose up -d mailpit; read them on http://127.0.0.1:8025).
# Runs use the local AI and the sandbox like the API; files and AI keys are mounted read-only.
# Keep this window open; Ctrl+C stops the
# worker. Killing it in the middle of a run is safe: the next start finishes the run.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
set -a; . "$here/.env"; set +a
db=127.0.0.1:5432/remfoundry

docker rm -f remos-dev-worker >/dev/null 2>&1 || true
echo "Worker started. Keep this window open; Ctrl+C stops it." >&2
tty=(); [ -t 0 ] && tty=(-it)
exec docker run --rm --init "${tty[@]}" --name remos-dev-worker --network host \
  -v "$repo:/repo" -w /repo/backend -v remos-test-venv:/venv -e PYTHONDONTWRITEBYTECODE=1 \
  -e REM_APP_DATABASE_URL="postgresql+psycopg://rem_app:${REM_APP_PASSWORD}@$db" \
  -e REM_TEST_MAILBOX_SMTP="${REM_TEST_MAILBOX_SMTP:-127.0.0.1:1025}" \
  -e REM_LOCAL_AI_URL="${REM_LOCAL_AI_URL:-http://127.0.0.1:8090}" \
  -e REM_SANDBOX_URL="${REM_SANDBOX_URL:-http://127.0.0.1:8100}" -e REM_SANDBOX_SECRET \
  -v remos-dev-files:/files:ro -e REM_FILE_STORE_DIR=/files \
  -v remos-dev-secrets:/secrets:ro -e REM_SECRET_DIR=/secrets \
  remos-dev-python /venv/bin/python -m app.workflows.worker
