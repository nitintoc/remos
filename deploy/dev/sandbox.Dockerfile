# Development and tests of the sandbox runner: the dev Python image plus Docker's client.
FROM remos-dev-python
RUN apt-get update && apt-get install -y --no-install-recommends docker-cli \
    && rm -rf /var/lib/apt/lists/*
