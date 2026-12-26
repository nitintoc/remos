#!/usr/bin/env bash
# Tests of the document reader inside its own image, with no network, inside WSL.
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/reader-test-wsl.sh [pytest args]
# The first build downloads Docling, PyTorch and the models (about 2 GB). CHECK=lint runs ruff.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
docker build -q -t remfoundry-doc-reader:dev "$repo/doc-reader" >/dev/null
docker build -q -t remos-dev-reader-test -f "$here/reader-test.Dockerfile" "$here" >/dev/null
run=(docker run --rm --network none --memory 3g --memory-swap 3g --cpus 4 --read-only
  --tmpfs /tmp:rw,size=512m -v "$repo/doc-reader:/src:ro" -w /src
  -e PYTHONPATH=/src -e PYTHONDONTWRITEBYTECODE=1 --entrypoint "" remos-dev-reader-test)
if [ "${CHECK:-}" = lint ]; then
  exec "${run[@]}" sh -c "ruff format --check --no-cache . && ruff check --no-cache ."
fi
exec "${run[@]}" python -m pytest -q -p no:cacheprovider "$@"
