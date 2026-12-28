#!/usr/bin/env bash
# Builds dist/remfoundry-<version>.wsl on a Linux machine with Docker (WSL 2 or CI).
#   bash installer/build-image.sh
# Steps: build the api, web, sandbox and document reader containers, save all container images, build the WSL image
# around them, export it as a gzip tar named .wsl, and record versions and digests.
# Built and tested on the dev laptop inside WSL (docs/packaging-trial.md).
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(pwd)

# Files that run inside Linux must have Linux line endings: a script saved with Windows line
# endings does not start ("bash\r: No such file"), and the package would not come up.
crlf=$(grep -rlI $'\r' installer/image/rootfs installer/containers doc-reader/Dockerfile \
  sandbox-runner/Dockerfile sandbox-runner/image/Dockerfile 2>/dev/null || true)
if [ -n "$crlf" ]; then echo "Windows line endings in: $crlf" >&2; exit 1; fi

version=${REM_VERSION:-$(git describe --tags --always --dirty 2>/dev/null || date +%Y%m%d%H%M)}
work="$root/build"
dist="$root/dist"
rm -rf "$work"; mkdir -p "$work/images" "$dist"
echo "$version" > "$work/VERSION"

# The local AI program, pinned to one build by its digest (b13719, shipped in 0.2.0-m2 and tested
# on the new laptop): the upstream tag "server" moves with every build. Saved under its own tag,
# which the installed package starts without looking online.
local_ai=ghcr.io/ggml-org/llama.cpp@sha256:39d531ef01cf30b251ab62fcab590bd8476e8a47f03f371ac6b0830859759365
local_ai_tag=ghcr.io/ggml-org/llama.cpp:server-b13719
third_party=(postgres:18.7-trixie "$local_ai" axllent/mailpit:v1.35.1)

echo "== containers"
docker build -f installer/containers/api.Dockerfile -t "remfoundry/api:$version" .
docker build -f installer/containers/web.Dockerfile -t "remfoundry/web:$version" .
docker build -t "remfoundry/sandbox-runner:$version" sandbox-runner
docker build -t "remfoundry/sandbox-python:$version" sandbox-runner/image
docker build -t "remfoundry/doc-reader:$version" doc-reader
pull() {  # downloads can drop on some networks: try a few times
  for attempt in 1 2 3 4 5; do
    docker pull "$1" && return 0
    echo "Download of $1 failed (attempt $attempt), retrying..." >&2; sleep 10
  done
  return 1
}
base=(debian:trixie node:26.14.0-trixie-slim ghcr.io/astral-sh/uv:0.14.0 python:3.12-slim-trixie)
# Base images are pulled by name too, so their exact digests can be recorded below.
for img in "${third_party[@]}" "${base[@]}"; do pull "$img"; done
docker tag "$local_ai" "$local_ai_tag"

echo "== saving container images"
docker save -o "$work/images/api.tar" "remfoundry/api:$version"
docker save -o "$work/images/web.tar" "remfoundry/web:$version"
docker save -o "$work/images/sandbox-runner.tar" "remfoundry/sandbox-runner:$version"
docker save -o "$work/images/sandbox-python.tar" "remfoundry/sandbox-python:$version"
docker save -o "$work/images/doc-reader.tar" "remfoundry/doc-reader:$version"
docker save -o "$work/images/postgres.tar" "${third_party[0]}"
docker save -o "$work/images/local-ai.tar" "$local_ai_tag"
docker save -o "$work/images/mailpit.tar" "${third_party[2]}"   # test mailbox, M3 only (M4 removes it)

echo "== WSL image"
docker build -f installer/image/Dockerfile -t "remfoundry/wsl:$version" .
cid=$(docker create "remfoundry/wsl:$version")
trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' EXIT
tarfile="$work/remfoundry.tar"
docker export -o "$tarfile" "$cid"
# Docker leaves these in an export; WSL writes resolv.conf itself (build-custom-distro guide).
for f in .dockerenv etc/resolv.conf; do tar --delete -f "$tarfile" "$f" 2>/dev/null || true; done
if tar -tf "$tarfile" | grep -qx 'etc/resolv.conf'; then echo "etc/resolv.conf still in image" >&2; exit 1; fi
gzip --best -c "$tarfile" > "$dist/remfoundry-$version.wsl"   # gzip as the WSL docs recommend
rm -f "$tarfile"

echo "== versions"
{
  echo "version=$version"
  for img in "${third_party[@]}" "${base[@]}"; do
    digest=$(docker image inspect --format '{{index .RepoDigests 0}}' "$img" 2>/dev/null) || digest=unknown
    echo "$img $digest"
  done
  docker run --rm "remfoundry/wsl:$version" sh -c 'dpkg-query -W docker-ce containerd.io docker-compose-plugin'
} > "$dist/versions-$version.txt"
echo "Built dist/remfoundry-$version.wsl"
