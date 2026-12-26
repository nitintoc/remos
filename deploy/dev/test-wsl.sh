#!/usr/bin/env bash
# Run backend checks inside WSL, for Windows machines where Smart App Control
# blocks the unsigned libpq DLL that psycopg needs (see docs/runbook-dev.md).
#
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/test-wsl.sh [pytest args]
#   CHECK=lint ... test-wsl.sh        # ruff instead of pytest (pyright: npx on Windows)
#
# Postgres comes from deploy/dev/compose.yaml. Python runs in a container with the
# exact versions from backend/uv.lock; the environment is kept in a docker volume.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"

docker compose -f "$here/compose.yaml" --env-file "$here/.env" up -d --wait postgres >&2
docker build -q -t remos-dev-python -f "$here/python.Dockerfile" "$here" >/dev/null

docker run --rm --network host \
  -v "$repo:/repo" -w /repo/backend \
  -v remos-test-venv:/venv -v remos-test-uv-cache:/uvcache \
  -e UV_PROJECT_ENVIRONMENT=/venv -e UV_CACHE_DIR=/uvcache -e HOME=/tmp \
  -e PYTHONDONTWRITEBYTECODE=1 -e CHECK="${CHECK:-test}" \
  remos-dev-python bash -c '
    set -euo pipefail
    [ -x /venv/bin/uv ] || { python -m venv /venv && /venv/bin/pip install -q uv==0.14.0; }
    /venv/bin/uv sync --frozen --all-groups -q
    if [ "$CHECK" = lint ]; then
      /venv/bin/ruff format --check . && /venv/bin/ruff check .
    else
      /venv/bin/python -m pytest -p no:cacheprovider -q --no-header "$@"
    fi' -- "$@"
