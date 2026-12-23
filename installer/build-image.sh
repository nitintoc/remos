#!/usr/bin/env bash
# Builds dist/remfoundry-<version>.wsl on a Linux machine with Docker (WSL 2 or CI).
#   bash installer/build-image.sh
# Steps: build the api and web containers, save all four container images, build the WSL image
# around them, export it as a gzip tar named .wsl, and record versions and digests.
# UNTESTED: not run yet (no Linux build machine on the dev PC, see docs/packaging-trial.md).
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(pwd)

version=${REM_VERSION:-$(git describe --tags --always --dirty 2>/dev/null || date +%Y%m%d%H%M)}
work="$root/build"
dist="$root/dist"
rm -rf "$work"; mkdir -p "$work/images" "$dist"
echo "$version" > "$work/VERSION"

third_party=(postgres:18.7-trixie ghcr.io/ggml-org/llama.cpp:server)

echo "== containers"
docker build -f installer/containers/api.Dockerfile -t "remfoundry/api:$version" .
docker build -f installer/containers/web.Dockerfile -t "remfoundry/web:$version" .
for img in "${third_party[@]}"; do docker pull "$img"; done

echo "== saving container images"
docker save -o "$work/images/api.tar" "remfoundry/api:$version"
docker save -o "$work/images/web.tar" "remfoundry/web:$version"
docker save -o "$work/images/postgres.tar" "${third_party[0]}"
docker save -o "$work/images/local-ai.tar" "${third_party[1]}"

echo "== WSL image"
docker build -f installer/image/Dockerfile -t "remfoundry/wsl:$version" .
cid=$(docker create "remfoundry/wsl:$version")
trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' EXIT
tarfile="$work/remfoundry.tar"
docker export -o "$tarfile" "$cid"
tar --delete -f "$tarfile" .dockerenv 2>/dev/null || true
gzip --best -c "$tarfile" > "$dist/remfoundry-$version.wsl"   # gzip as the WSL docs recommend
rm -f "$tarfile"

echo "== versions"
{
  echo "version=$version"
  for img in "${third_party[@]}" debian:trixie node:26.14.0-trixie-slim ghcr.io/astral-sh/uv:0.14.0; do
    echo "$img $(docker image inspect --format '{{index .RepoDigests 0}}' "$img" 2>/dev/null || echo unknown)"
  done
  docker run --rm "remfoundry/wsl:$version" sh -c 'dpkg-query -W docker-ce containerd.io docker-compose-plugin'
} > "$dist/versions-$version.txt"
echo "Built dist/remfoundry-$version.wsl"
