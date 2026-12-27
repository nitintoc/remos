#!/usr/bin/env bash
# Starts Rem Foundry (called by remfoundry.service). Safe to run again.
#  1. First time: creates /var/lib/remfoundry/.env with random passwords (spec 4.5).
#  2. First time and after an update: loads the container images shipped in
#     /opt/remfoundry/images, so no internet is needed.
#  3. Starts the containers and waits until they are healthy.
set -euo pipefail
state=/var/lib/remfoundry
install -d -m 0755 "$state" "$state/models"
version=$(cat /opt/remfoundry/VERSION)

if [ ! -s "$state/.env" ]; then
  rnd() { head -c 24 /dev/urandom | base64 | tr '+/' '-_' | tr -d '='; }
  tmp=$(mktemp "$state/.env.XXXXXX")   # mktemp creates it readable by root only
  {
    echo "POSTGRES_SUPERUSER_PASSWORD=$(rnd)"
    echo "REM_MIGRATOR_PASSWORD=$(rnd)"
    echo "REM_APP_PASSWORD=$(rnd)"
    echo "REM_SESSION_SECRET=$(rnd)"
    echo "REM_SANDBOX_SECRET=$(head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '=')"
    echo "REM_READER_SECRET=$(head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '=')"
  } > "$tmp"
  mv "$tmp" "$state/.env"
fi
# Added in M2: the shared secrets between the API and the sandbox runner and the document
# reader. Older installations get them on their first start after the update.
for name in REM_SANDBOX_SECRET REM_READER_SECRET; do
  if ! grep -q "^$name=" "$state/.env"; then
    rnd() { head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '='; }
    (umask 077; cp "$state/.env" "$state/.env.new"; echo "$name=$(rnd)" >> "$state/.env.new")
    mv "$state/.env.new" "$state/.env"
  fi
done
# REM_VERSION follows the installed image, so an update switches containers.
(umask 077; grep -v '^REM_VERSION=' "$state/.env" > "$state/.env.new" || true)
echo "REM_VERSION=$version" >> "$state/.env.new"
mv "$state/.env.new" "$state/.env"

loaded="$state/images-loaded"
if [ "$(cat "$loaded" 2>/dev/null)" != "$version" ]; then
  for f in /opt/remfoundry/images/*.tar; do
    docker load --input "$f"
  done
  echo "$version" > "$loaded"
fi

# The installer copies the model and its image reader to $state/models (model.gguf and
# mmproj.gguf). Without them local AI stays off; everything else still works (spec 4.9).
profiles=()
if [ -f "$state/models/model.gguf" ] && [ -f "$state/models/mmproj.gguf" ]; then
  profiles=(--profile ai)
else
  echo "No model file: local AI stays off." >&2
fi

cd /opt/remfoundry
exec docker compose --env-file "$state/.env" "${profiles[@]}" up -d --wait --remove-orphans
