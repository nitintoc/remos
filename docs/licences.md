# Licences of dependencies

Rem Foundry is AGPL-3.0 (docs/decisions/0003). Every dependency must be compatible.
Versions are pinned in `backend/uv.lock` and `apps/web/package-lock.json`.
Last checked 2026-12-27 from installed package metadata; the libraries bundled in the CAD wheel from its THIRD-PARTY-NOTICES.txt (shipped in the wheel since 8.0.1.2.0).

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
| dbos (DBOS Transact) | 3.9.0 | MIT | backend (workflow engine, M3, decision 0020). Its optional add-on dbos-enterprise is proprietary: not installed, not used, and a test checks that |
| croniter | 8.0.1 | MIT | backend (needed by dbos) |
| greenlet | 3.5.6 | MIT AND PSF-2.0 | backend (needed by dbos) |
| python-dateutil | 4.0.0 | BSD-3-Clause | backend (needed by dbos) |
| pyyaml | 6.0.5 | MIT | backend (needed by dbos) |
| tzdata | 2026.6 | Apache-2.0 | backend, on Windows only (needed by python-dateutil and psycopg); not in the Linux image |
| cadquery-ocp-novtk (Python binding "OCP") | 8.0.1.2.0 | Apache-2.0 | backend (CAD analyzer, M2). 8.0.1.0.0 and 8.0.1.1.0 were withdrawn upstream for missing licence texts; 8.0.1.2.0 ships them all |
| cadquery-ocp-proxy | 8.0.1.2.0 | Apache-2.0 | backend (version marker for the above) |
| Open CASCADE Technology (bundled in the wheel above, 51 libTK* libraries) | 8.0.1 | LGPL-2.1-only WITH OCCT-exception-1.0 | backend. The exception asks for a prominent notice that the product uses Open CASCADE: add it to the About text and the support file before M5 |
| FreeImage (bundled in the wheel above) | 3.17.0 | GPL-2.0 or GPL-3.0 or FreeImage Public License 1.0 (we take GPL-3.0, which AGPL-3.0 section 13 allows) | backend. The reader never loads images; FreeImage 3.18 is no longer maintained upstream |
| LibRaw (bundled in the wheel above) | 0.19.5 | BSD-3-Clause and (CDDL-1.0 or LGPL-2.1-only); we take LGPL-2.1 | backend |
| GCC OpenMP runtime libgomp (bundled) | 8.5.0 | GPL-3.0+ with the GCC Runtime Library Exception 3.1 | backend |
| FreeType (bundled) | 2.9.1 | FTL or GPL-2.0+ (plus BSD, MIT, zlib parts) | backend |
| Other libraries bundled in the OCP wheel: OpenEXR/IlmBase 2.2.0, JasPer 2.0.14, jxrlib 1.1, OpenJPEG 2.4.0, libtiff 4.0.9 (rebuilt without the GPL JBIG codec), libpng 1.6.34, libjpeg-turbo 1.5.3, libwebp 1.0.0, Little CMS 2.9, Fontconfig 2.13.1, fmt 6.2.1, bzip2 1.0.6, xz 5.2.4, libuuid 2.32.1; compiled in: RapidJSON, pybind11 3.1.0 | as listed | BSD, MIT, zlib, IJG, JasPer (MIT-style) or public domain, per the wheel's notice; all compatible | backend. The wheel names the source packages (AlmaLinux 8) in CORRESPONDING-SOURCE.txt: for the LGPL and GPL parts above, the package must pass on that source offer with the Open CASCADE notice before M5 |
| Mailpit (container axllent/mailpit) | v1.35.1 | MIT | test mailbox container, M3 only (decision 0021); removed in M4 |
| libgl1 (Debian package, needed to import OCP) | trixie | MIT-style (Mesa/libglvnd) | API image |
| gVisor (runsc, containerd-shim-runsc-v1) | release-20261225.0 | Apache-2.0 | WSL image (sandbox runtime, M2) |
| docker-cli (Debian package) | 26.1.5+dfsg1 | Apache-2.0 | sandbox runner image |
| python:3.12-slim-trixie (base of both sandbox images) | 3.12 | PSF-2.0 and Debian package licences | sandbox images |
| docling, docling-slim, docling-core, docling-ibm-models, docling-parse | 2.159.2, 2.159.2, 2.110.0, 4.0.6, 7.29.1 | MIT | document reader image (M2 step 7) |
| torch, torchvision (CPU builds) | 2.16.0+cpu, 0.29.2+cpu | BSD-3-Clause, with bundled parts under Apache-2.0, BSD-2-Clause, BSL-1.0, ISC, MIT, Zlib | document reader image |
| onnxruntime | 1.32.0 | MIT | document reader image (scan reading) |
| rapidocr | 3.10.1 | Apache-2.0 | document reader image |
| transformers | 5.27.1 | Apache-2.0 | document reader image |
| Other Python packages in the reader image (doc-reader/constraints.txt, about 100) | as pinned | **not yet checked one by one**; covered by the full report before M5 | document reader image |
| Model: Docling layout "heron" | as in doc-reader/models.sha256 | Apache-2.0 | document reader image |
| Model: TableFormer (docling-models) | as in doc-reader/models.sha256 | CDLA-Permissive-2.0: ship its licence text with the package | document reader image |
| Model: PP-OCRv6 small detection and recognition, text-direction classifier (via RapidOCR) | as in doc-reader/models.sha256 | Apache-2.0 upstream (PaddleOCR); **confirm** at the source before bundling | document reader image |
| libgl1, libglib2.0-0 (Debian packages) | trixie | MIT-style, LGPL-2.1+ | document reader image |
| next | 16.5.3 | MIT | web |
| react, react-dom | 19.3.1 | MIT | web |
| geist (font files) | 1.10.0 | OFL-1.1 | web |
| three (three.js) | 0.188.0 | MIT | web (the 3D view of a part on the review screen, M3 step 6, decision 0025; loaded only on that screen) |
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
| @types/three | 0.188.0 | MIT |
| Mailpit (test mailbox image) | 1.35.1 | MIT |
| Inno Setup (builds the Windows installer; not shipped) | 7.1.1 | Inno Setup License: free for any purpose incl. commercial; the website asks commercial users to buy a licence (a request, not a term) |

## Still to check before bundling

- llama.cpp `llama-server` (MIT, confirm at the pinned release)
- The model file: licence read on the model's own page (SPEC 4.9)
- Exact Docker Engine and package versions inside the image (written to dist/versions-*.txt by the build)
- gVisor (Apache-2.0, confirm), Open CASCADE binding, DBOS Transact
- The PP-OCR model files' licence at their source, and the CDLA-Permissive-2.0 text in the package
