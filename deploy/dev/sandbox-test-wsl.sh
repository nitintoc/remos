#!/usr/bin/env bash
# Tests of the sandbox runner with real Docker and gVisor, inside WSL.
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/sandbox-test-wsl.sh [pytest args]
# Needs gVisor registered with Docker (see docs/runbook-dev.md). CHECK=lint runs ruff instead.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
docker build -q -t remos-dev-python -f "$here/python.Dockerfile" "$here" >/dev/null
docker build -q -t remos-dev-sandbox -f "$here/sandbox.Dockerfile" "$here" >/dev/null
docker build -q -t remfoundry-sandbox-python:dev "$repo/sandbox-runner/image" >/dev/null
run=(docker run --rm -v "$repo:/repo" -w /repo/sandbox-runner -v remos-test-venv:/venv
  -v /var/run/docker.sock:/var/run/docker.sock -e PYTHONDONTWRITEBYTECODE=1
  -e REM_SANDBOX_IMAGE=remfoundry-sandbox-python:dev remos-dev-sandbox)
if [ "${CHECK:-}" = lint ]; then
  exec "${run[@]}" bash -c "/venv/bin/ruff format --check . && /venv/bin/ruff check ."
fi
exec "${run[@]}" /venv/bin/python -m pytest -q -p no:cacheprovider "$@"
