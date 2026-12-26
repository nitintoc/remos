# The Rem Foundry WSL image: Debian with systemd and Docker Engine, plus the app's containers
# as saved image files. build.sh exports this as a .wsl file (WSL docs: build-custom-distro).
# UNTESTED: not built yet (no Linux build machine on the dev PC, see docs/packaging-trial.md).
FROM debian:trixie

ARG DEBIAN_FRONTEND=noninteractive
# gVisor for the sandbox (SPEC 9.5), the release tested in M2 (docs/decisions/0008, 0012).
# runsc install registers it with Docker in /etc/docker/daemon.json.
ARG GVISOR_RELEASE=20261225
RUN apt-get update \
 && apt-get install -y --no-install-recommends systemd systemd-sysv dbus ca-certificates curl gnupg \
 && install -m 0755 -d /etc/apt/keyrings \
 && curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc \
 && echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable" \
      > /etc/apt/sources.list.d/docker.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-compose-plugin zstd \
 && GVISOR=https://storage.googleapis.com/gvisor/releases/release/${GVISOR_RELEASE}/x86_64 \
 && cd /tmp && curl -fsSLO "$GVISOR/gvisor.tar.zstd" && curl -fsSLO "$GVISOR/gvisor.tar.zstd.sha512" \
 && sha512sum -c gvisor.tar.zstd.sha512 && tar --zstd -xf gvisor.tar.zstd -C /usr/local/bin \
 && rm -f gvisor.tar.zstd gvisor.tar.zstd.sha512 && /usr/local/bin/runsc install \
 && apt-get purge -y gnupg curl && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

COPY installer/image/rootfs/ /
COPY deploy/postgres/init-roles.sh deploy/postgres/roles.sql /opt/remfoundry/postgres/
COPY build/images/ /opt/remfoundry/images/
COPY build/VERSION /opt/remfoundry/VERSION

# WSL requirements: wsl.conf and wsl-distribution.conf owned by root with mode 0644,
# no password hashes. resolv.conf (WSL writes it) is removed by build-image.sh after export,
# because Docker mounts its own over it during the build.
RUN chown root:root /etc/wsl.conf /etc/wsl-distribution.conf \
 && chmod 0644 /etc/wsl.conf /etc/wsl-distribution.conf /etc/systemd/system/remfoundry.service \
 && chmod 0755 /opt/remfoundry/bin/start.sh /opt/remfoundry/postgres/init-roles.sh \
 && chmod 0644 /opt/remfoundry/postgres/roles.sql \
 && systemctl enable docker.service remfoundry.service \
 && passwd -l root
