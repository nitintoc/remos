"""Starts the document reader. Settings come from the environment:

REM_READER_SECRET     shared secret, at least 32 characters (required)
REM_READER_HOST       address to listen on (default 127.0.0.1)
REM_READER_PORT       port (default 8110)
REM_READER_MODELS     the bundled models (default /models)
REM_READER_CHECKSUMS  their SHA-256 list (default /opt/rf/models.sha256)
"""

import logging
import os
import sys
from pathlib import Path
from typing import Any

from doc_reader import reading
from doc_reader.server import Reader, make_server


class DoclingFiles:
    def __init__(self, models: Path, checksums: Path) -> None:
        self.models = models
        self.checksums = checksums
        self.limits = reading.Limits()

    def kinds(self) -> set[str]:
        return set(reading.EXTENSIONS)

    def probe(self) -> bool:
        return reading.models_intact(self.models, self.checksums)

    def read(self, kind: str, data: bytes) -> dict[str, Any]:
        return reading.read_file(kind, data, self.models, self.limits)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    secret = os.environ.pop("REM_READER_SECRET", "")  # kept in memory only, not in the env
    files = DoclingFiles(
        Path(os.environ.get("REM_READER_MODELS", "/models")),
        Path(os.environ.get("REM_READER_CHECKSUMS", "/opt/rf/models.sha256")),
    )
    try:
        reader = Reader(secret, files)
    except ValueError as exc:
        sys.exit(str(exc))
    reader.prove()
    host = os.environ.get("REM_READER_HOST", "127.0.0.1")
    port = int(os.environ.get("REM_READER_PORT", "8110"))
    server = make_server(host, port, reader)
    logging.getLogger("doc_reader").info("Listening on %s:%d", host, port)
    server.serve_forever()


if __name__ == "__main__":
    main()
