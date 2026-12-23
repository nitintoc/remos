# 0006: Trial installer and image layout

Date: 2026-12-23. Status: accepted by the product owner (Inno Setup); the rest is a trial design.

**Installer tool: Inno Setup 7.1.1.** Free for any purpose, plain scripting, splits large payloads into
`.bin` files (required above 4.2 GB compressed). It has no built-in "continue after restart", so setup
copies itself to `C:\ProgramData\RemFoundry\setup` and registers a RunOnce entry before asking for the
restart. The trial installer is **unsigned**; signing is decided before M5.

**Image:** one WSL image (`.wsl`, a gzip tar per Microsoft's build-custom-distro guide), Debian trixie
with systemd and Docker Engine. The app's containers (postgres, api, web, local-ai) are saved inside it
and loaded on first start, so installing needs no internet. Passwords are generated on first start.
Windows drives are not mounted and Windows programs cannot be started from inside (wsl.conf).

**One address:** the web container listens on 127.0.0.1:3000 and forwards `/api` to the API (Next.js
rewrite). The spec's "local proxy" program is not chosen yet; adding one later does not change the
image layout.

**Start at boot:** a scheduled task (at start-up, S4U, as the installing user) keeps a WSL session
open so the distribution does not idle out. Microsoft does not document starting a distribution before
login, so this is trial question 1, not a promise.

Open risks are tracked in docs/packaging-trial.md.
