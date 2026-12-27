#!/usr/bin/env bash
# DEVELOPER TOOL: proposes one sample email in the dev shop of OWNER_EMAIL (M3 step 2).
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/sample-email-wsl.sh OWNER_EMAIL
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
set -a; . "$here/.env"; set +a
docker run --rm --network host -v "$repo:/repo" -w /repo/backend -v remos-test-venv:/venv \
  -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/repo/backend \
  -e REM_APP_DATABASE_URL="postgresql+psycopg://rem_app:${REM_APP_PASSWORD}@127.0.0.1:5432/remfoundry" \
  remos-dev-python /venv/bin/python /repo/deploy/dev/sample_email.py "$1"
