#!/usr/bin/env bash
# Development API inside WSL (see test-wsl.sh for why). Migrates, then serves on
# 127.0.0.1:8000, which WSL forwards to Windows, so `npm run dev` there works as before.
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/api-wsl.sh
# Runs in this window: keep it open. WSL stops Ubuntu, with everything in it, a few seconds
# after its last window closes. Ctrl+C stops the API.
# Local AI for development: llama-server on 127.0.0.1:8090 (REM_LOCAL_AI_URL).
# Script tools: the sandbox runner on 127.0.0.1:8100 (sandbox-wsl.sh); without it they refuse.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
set -a; . "$here/.env"; set +a
db=127.0.0.1:5432/remfoundry

docker compose -f "$here/compose.yaml" --env-file "$here/.env" up -d --wait postgres >&2
docker build -q -t remos-dev-python -f "$here/python.Dockerfile" "$here" >/dev/null
docker rm -f remos-dev-api >/dev/null 2>&1 || true

common=(--network host -v "$repo:/repo" -w /repo/backend -v remos-test-venv:/venv
  -v remos-test-uv-cache:/uvcache -e UV_PROJECT_ENVIRONMENT=/venv -e UV_CACHE_DIR=/uvcache
  -e PYTHONDONTWRITEBYTECODE=1)
docker run --rm "${common[@]}" \
  -e REM_MIGRATOR_DATABASE_URL="postgresql+psycopg://rem_migrator:${REM_MIGRATOR_PASSWORD}@$db" \
  remos-dev-python bash -c '
    [ -x /venv/bin/uv ] || { python -m venv /venv && /venv/bin/pip install -q uv==0.14.0; }
    /venv/bin/uv sync --frozen --all-groups -q && /venv/bin/python -m alembic upgrade head'
# The API itself never gets the migrator password.
echo "API on http://127.0.0.1:8000. Keep this window open; Ctrl+C stops it." >&2
tty=(); [ -t 0 ] && tty=(-it)   # Ctrl+C reaches the API when run in a window
exec docker run --rm --init "${tty[@]}" --name remos-dev-api "${common[@]}" \
  -e REM_APP_DATABASE_URL="postgresql+psycopg://rem_app:${REM_APP_PASSWORD}@$db" \
  -e REM_LOCAL_AI_URL="${REM_LOCAL_AI_URL:-http://127.0.0.1:8090}" \
  -e REM_SANDBOX_URL="${REM_SANDBOX_URL:-http://127.0.0.1:8100}" -e REM_SANDBOX_SECRET \
  -e REM_READER_URL="${REM_READER_URL:-http://127.0.0.1:8110}" -e REM_READER_SECRET \
  -v remos-dev-files:/files -e REM_FILE_STORE_DIR=/files \
  -v remos-dev-secrets:/secrets -e REM_SECRET_DIR=/secrets \
  remos-dev-python /venv/bin/python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
