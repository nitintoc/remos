#!/usr/bin/env bash
# Writes deploy/dev/.env with random passwords. There are no default passwords (section 4.5).
set -euo pipefail
cd "$(dirname "$0")"
rnd() { python3 -c 'import secrets;print(secrets.token_urlsafe(32))' 2>/dev/null || py -c 'import secrets;print(secrets.token_urlsafe(32))'; }
if [ -f .env ]; then
  # Added later: the shared secret between the API and the sandbox runner (M2 step 4).
  if ! grep -q '^REM_SANDBOX_SECRET=' .env; then
    echo "REM_SANDBOX_SECRET=$(rnd)" >> .env
    echo "Added REM_SANDBOX_SECRET to deploy/dev/.env"
  else
    echo ".env exists, leaving it alone."
  fi
  exit 0
fi
cat > .env <<ENV
POSTGRES_SUPERUSER_PASSWORD=$(rnd)
REM_MIGRATOR_PASSWORD=$(rnd)
REM_APP_PASSWORD=$(rnd)
REM_SESSION_SECRET=$(rnd)
REM_SANDBOX_SECRET=$(rnd)
ENV
echo "Wrote deploy/dev/.env"
