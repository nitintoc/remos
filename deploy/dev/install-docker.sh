#!/usr/bin/env bash
# Installs Docker Engine inside WSL 2 Ubuntu for development (docs/decisions/0004).
# Follows Docker's apt repository instructions for Ubuntu. Run once, inside Ubuntu:
#   bash /mnt/c/Users/<you>/remos/deploy/dev/install-docker.sh
set -euo pipefail

if ! grep -qi microsoft /proc/version; then
  echo "This script is meant for Ubuntu inside WSL 2." >&2; exit 1
fi

# WSL needs systemd for Docker to start by itself.
if ! grep -qs '^systemd=true' /etc/wsl.conf; then
  printf '[boot]\nsystemd=true\n' | sudo tee -a /etc/wsl.conf >/dev/null
  echo "Turned on systemd. In Windows, run 'wsl --shutdown', open Ubuntu again and rerun this script."
  exit 0
fi

sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
codename="$(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")"
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${codename} stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
echo "Docker is installed. Close Ubuntu and open it again so your user can run docker without sudo."
docker --version
