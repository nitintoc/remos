#!/usr/bin/env bash
# Writes deploy/dev/.env with random passwords. There are no default passwords (section 4.5).
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] && { echo ".env exists, leaving it alone."; exit 0; }
rnd() { python3 -c 'import secrets;print(secrets.token_urlsafe(24))' 2>/dev/null || py -c 'import secrets;print(secrets.token_urlsafe(24))'; }
cat > .env <<ENV
POSTGRES_SUPERUSER_PASSWORD=$(rnd)
REM_MIGRATOR_PASSWORD=$(rnd)
REM_APP_PASSWORD=$(rnd)
REM_SESSION_SECRET=$(rnd)
ENV
echo "Wrote deploy/dev/.env"
