#!/usr/bin/env bash
# Development document reader inside WSL (SPEC 10.1), on 127.0.0.1:8110. Runs in this window:
# keep it open; Ctrl+C stops it.
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/reader-wsl.sh
# It gets file bytes from the API only. In development it uses the host network so the API can
# reach it; the installed version has no internet (compose.yaml).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
set -a; . "$here/.env"; set +a
[ -n "${REM_READER_SECRET:-}" ] || { echo "Run deploy/dev/make-env.sh first." >&2; exit 1; }
docker build -q -t remfoundry-doc-reader:dev "$repo/doc-reader" >/dev/null
docker rm -f remos-dev-reader >/dev/null 2>&1 || true
echo "Document reader on http://127.0.0.1:8110. Keep this window open; Ctrl+C stops it." >&2
tty=(); [ -t 0 ] && tty=(-it)
# The secret is passed by name only, so it never shows in the process list.
exec docker run --rm --init "${tty[@]}" --name remos-dev-reader --network host \
  --memory 3g --memory-swap 3g --cpus 4 --read-only --tmpfs /tmp:rw,size=512m \
  --cap-drop ALL --security-opt no-new-privileges \
  -e REM_READER_SECRET -e REM_READER_HOST=127.0.0.1 -e REM_READER_PORT=8110 \
  remfoundry-doc-reader:dev
