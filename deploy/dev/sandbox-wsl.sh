#!/usr/bin/env bash
# Development sandbox runner inside WSL (SPEC 9.5), on 127.0.0.1:8100. Needs gVisor registered
# with Docker (docs/runbook-dev.md). Runs in this window: keep it open; Ctrl+C stops it.
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/sandbox-wsl.sh
# The runner is the only part with Docker access (the socket below). The API never gets it.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
set -a; . "$here/.env"; set +a
[ -n "${REM_SANDBOX_SECRET:-}" ] || { echo "Run deploy/dev/make-env.sh first." >&2; exit 1; }
docker build -q -t remfoundry-sandbox-python:dev "$repo/sandbox-runner/image" >/dev/null
docker build -q -t remfoundry-sandbox-runner:dev "$repo/sandbox-runner" >/dev/null
docker rm -f remos-dev-sandbox >/dev/null 2>&1 || true
echo "Sandbox runner on http://127.0.0.1:8100. Keep this window open; Ctrl+C stops it." >&2
tty=(); [ -t 0 ] && tty=(-it)
# The secret is passed by name only, so it never shows in the process list.
exec docker run --rm --init "${tty[@]}" --name remos-dev-sandbox --network host \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -e REM_SANDBOX_SECRET -e REM_SANDBOX_IMAGE=remfoundry-sandbox-python:dev \
  -e REM_SANDBOX_HOST=127.0.0.1 -e REM_SANDBOX_PORT=8100 \
  remfoundry-sandbox-runner:dev
