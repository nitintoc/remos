# The sandbox runner service (SPEC 9.5). The only part of Rem Foundry with Docker access:
# it gets the Docker socket, the API and worker never do. Standard library Python and Docker's
# command line client; the box image (image/Dockerfile) is built and bundled separately.
FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends docker-cli \
    && rm -rf /var/lib/apt/lists/*
COPY sandbox_runner /usr/local/lib/python3.12/site-packages/sandbox_runner
USER root
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "-I", "-m", "sandbox_runner"]
