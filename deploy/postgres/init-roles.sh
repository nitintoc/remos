#!/usr/bin/env bash
# Docker entrypoint hook: runs roles.sql (the roles from section 5.3) on first start.
# REM_MIGRATOR_PASSWORD and REM_APP_PASSWORD come from the container environment.
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" -d postgres -f /opt/remfoundry/roles.sql
