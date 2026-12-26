#!/usr/bin/env bash
# Model comparison (M2 step 9, docs/decisions/0019). Runs the example cases against one model:
#   wsl -d Ubuntu-24.04 -- bash /mnt/c/<path>/remos/deploy/dev/evals-wsl.sh \
#       --provider local --label "Qwen3.5-4B" --size-mb 3412 --out evals/results/qwen.jsonl
#   then: ... evals-wsl.sh report evals/results/*.jsonl
# Needs the sandbox runner (sandbox-wsl.sh) for the drafted tools, and for --provider local the
# llama-server on REM_LOCAL_AI_URL (default 127.0.0.1:8090). An outside provider uses the key a
# shop added on the AI page: give that shop's id with --org; the key is read from the dev secret
# store and never printed.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
set -a; . "$here/.env"; set +a
db=127.0.0.1:5432/remfoundry

module=evals.run
if [ "${1:-}" = report ]; then module=evals.report; shift; fi

exec docker run --rm --network host -v "$repo:/repo" -w /repo/backend -v remos-test-venv:/venv \
  -e PYTHONDONTWRITEBYTECODE=1 \
  -e REM_APP_DATABASE_URL="postgresql+psycopg://rem_app:${REM_APP_PASSWORD}@$db" \
  -e REM_LOCAL_AI_URL="${REM_LOCAL_AI_URL:-http://127.0.0.1:8090}" \
  -e REM_SANDBOX_URL="${REM_SANDBOX_URL:-http://127.0.0.1:8100}" -e REM_SANDBOX_SECRET \
  -v remos-dev-secrets:/secrets -e REM_SECRET_DIR=/secrets \
  remos-dev-python /venv/bin/python -m "$module" "$@"
