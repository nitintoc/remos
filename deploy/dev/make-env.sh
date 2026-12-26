#!/usr/bin/env bash
# Writes deploy/dev/.env with random passwords. There are no default passwords (section 4.5).
set -euo pipefail
cd "$(dirname "$0")"
rnd() { python3 -c 'import secrets;print(secrets.token_urlsafe(32))' 2>/dev/null || py -c 'import secrets;print(secrets.token_urlsafe(32))'; }
if [ -f .env ]; then
  # Added later: shared secrets between the API and the sandbox runner (M2 step 4) and the
  # document reader (M2 step 7).
  added=0
  for name in REM_SANDBOX_SECRET REM_READER_SECRET; do
    if ! grep -q "^$name=" .env; then
      echo "$name=$(rnd)" >> .env
      echo "Added $name to deploy/dev/.env"
      added=1
    fi
  done
  [ "$added" = 1 ] || echo ".env exists, leaving it alone."
  exit 0
fi
cat > .env <<ENV
POSTGRES_SUPERUSER_PASSWORD=$(rnd)
REM_MIGRATOR_PASSWORD=$(rnd)
REM_APP_PASSWORD=$(rnd)
REM_SESSION_SECRET=$(rnd)
REM_SANDBOX_SECRET=$(rnd)
REM_READER_SECRET=$(rnd)
ENV
echo "Wrote deploy/dev/.env"
