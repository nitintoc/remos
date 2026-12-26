# API container (also runs migrations as a one-shot). Build context: repository root.
# Base images are pinned by tag here; build.sh records the exact digests in dist/versions.txt.
# UNTESTED: not built yet (no Linux build machine on the dev PC, see docs/packaging-trial.md).
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM debian:trixie-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /opt/remfoundry/backend
COPY backend/pyproject.toml backend/uv.lock ./
# Python 3.12 as pyproject.toml requires; exact packages from uv.lock, no dev tools.
RUN uv python install 3.12 && uv sync --frozen --no-dev --no-install-project
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./

FROM debian:trixie-slim
# libgl1: the Open CASCADE libraries of the CAD analyzer link against libGL, even without a screen.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10001 --home /nonexistent --shell /usr/sbin/nologin rem
COPY --from=build /opt/python /opt/python
COPY --from=build /opt/remfoundry/backend /opt/remfoundry/backend
WORKDIR /opt/remfoundry/backend
# The app package itself is not installed (uv sync --no-install-project), so put it on the path.
ENV PATH=/opt/remfoundry/backend/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/remfoundry/backend
# Stored files (M1). Owned by rem, so the "files" volume mounted here gets the same owner.
RUN mkdir -p /var/lib/remfoundry/files && chown rem:rem /var/lib/remfoundry/files && chmod 700 /var/lib/remfoundry/files
ENV REM_FILE_STORE_DIR=/var/lib/remfoundry/files
# The secret store (decision 0018): keys people give the app, readable only by this user.
RUN mkdir -p /var/lib/remfoundry/secrets && chown rem:rem /var/lib/remfoundry/secrets && chmod 700 /var/lib/remfoundry/secrets
ENV REM_SECRET_DIR=/var/lib/remfoundry/secrets
USER rem
EXPOSE 8000
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
