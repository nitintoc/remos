# Python for development checks in WSL (test-wsl.sh, api-wsl.sh): the same base as the product's
# Python plus the system library the CAD analyzer needs (see installer/containers/api.Dockerfile).
FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 && rm -rf /var/lib/apt/lists/*
