# 0005 Python type checker: pyright instead of mypy

Date: 2026-12-23.

**Context.** On the development PC, Windows Smart App Control blocks mypy's compiled files, and also its `librt` dependency when mypy is built from source.

**Decision.** Python type checks use pyright in strict mode (`backend/pyproject.toml`, run with `npx pyright@1.1.414`). It is a development tool only and is not shipped.

**Also noted.** Something on this PC re-signs HTTPS traffic with a local root certificate (antivirus or network filter). Node needs `NODE_OPTIONS=--use-system-ca`. The packaging trial must test the same case for sign-in to Gmail and Outlook and for downloads (SPEC 4.6, antivirus row).
