# 0004 Development environment: Docker Engine inside WSL 2

Date: 2026-12-22.

**Decision.** Development on Windows uses WSL 2 with Ubuntu 24.04 and Docker Engine installed inside it, not Docker Desktop. Script: `deploy/dev/install-docker.sh`.

**Reason.** This matches the product (Linux services inside WSL 2, no Docker Desktop, section 4.6), allows gVisor tests on the same machine, and avoids Docker Desktop's licence terms for larger companies.
