# Licences of dependencies

Rem Foundry is AGPL-3.0 (docs/decisions/0003). Every dependency must be compatible.
Versions are pinned in `backend/uv.lock` and `apps/web/package-lock.json`.
Last checked 2026-12-23 from installed package metadata.

## Shipped with the product

| Package | Version | Licence | Where |
|---|---|---|---|
| fastapi | 0.168.4 | MIT | backend |
| uvicorn | 0.58.0 | BSD-3-Clause | backend |
| sqlalchemy | 2.1.10 | MIT | backend |
| alembic | 1.20.1 | MIT | backend |
| psycopg, psycopg-binary | 3.3.10 | LGPL-3.0-only | backend |
| pydantic | 2.14.4 | MIT | backend |
| pydantic-settings | 2.16.4 | MIT | backend |
| argon2-cffi | 25.1.0 | MIT | backend |
| httpx | 0.29.0 | BSD-3-Clause | backend (local AI; outside providers later) |
| next | 16.5.3 | MIT | web |
| react, react-dom | 19.3.1 | MIT | web |
| geist (font files) | 1.10.0 | OFL-1.1 | web |
| PostgreSQL | 18.7 | PostgreSQL Licence | package |
| Debian (image base, trixie) | 13 | DFSG free licences, per package | package |
| Docker Engine, containerd, Compose plugin | recorded at build | Apache-2.0 | package |
| Node.js (runs the web server) | 26.14.0 | MIT | package |
| CPython (via uv) | 3.12 | PSF-2.0 | package |
| WSL installer (bundled .msi) | to pin | MIT (repository licence; confirm for the released .msi) | Windows installer |

Indirect dependencies are listed in the lock files. A full report is generated before the first pilot (M5).

## Development and tests only (not shipped)

| Package | Version | Licence |
|---|---|---|
| pytest | 9.2.0 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |
| ruff | 0.17.8 | MIT |
| pyright | 1.1.414 | MIT |
| uv | 0.14.0 | MIT or Apache-2.0 |
| typescript | 5.9.3 | Apache-2.0 |
| eslint | 10.17.0 | MIT |
| @playwright/test | 1.66.1 | Apache-2.0 |
| Mailpit (test mailbox image) | 1.35.1 | MIT |
| Inno Setup (builds the Windows installer; not shipped) | 7.1.1 | Inno Setup License: free for any purpose incl. commercial; the website asks commercial users to buy a licence (a request, not a term) |

## Still to check before bundling

- llama.cpp `llama-server` (MIT, confirm at the pinned release)
- The model file: licence read on the model's own page (SPEC 4.9)
- Exact Docker Engine and package versions inside the image (written to dist/versions-*.txt by the build)
- gVisor (Apache-2.0, confirm), Docling, Open CASCADE binding, DBOS Transact
