"""Starts the sandbox runner. Settings come from the environment:

REM_SANDBOX_SECRET   shared secret, at least 32 characters (required)
REM_SANDBOX_IMAGE    the bundled box image (required)
REM_SANDBOX_HOST     address to listen on (default 127.0.0.1)
REM_SANDBOX_PORT     port (default 8100)
REM_SANDBOX_RUNTIME  Docker runtime name for gVisor (default runsc)
"""

import logging
import os
import sys
from typing import Any

from sandbox_runner import boxes
from sandbox_runner.boxes import Config
from sandbox_runner.server import Runner, make_server


class DockerBoxes:
    def probe(self, cfg: Config) -> bool:
        return boxes.probe(cfg)

    def run_box(self, cfg: Config, code: str, inputs: dict[str, Any]) -> dict[str, Any]:
        return boxes.run_box(cfg, code, inputs)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    secret = os.environ.pop("REM_SANDBOX_SECRET", "")  # kept in memory only, not in the env
    image = os.environ.get("REM_SANDBOX_IMAGE", "")
    if not image:
        sys.exit("REM_SANDBOX_IMAGE is not set.")
    cfg = Config(image=image, runtime=os.environ.get("REM_SANDBOX_RUNTIME", "runsc"))
    try:
        runner = Runner(cfg, secret, DockerBoxes())
    except ValueError as exc:
        sys.exit(str(exc))
    runner.prove()
    host = os.environ.get("REM_SANDBOX_HOST", "127.0.0.1")
    port = int(os.environ.get("REM_SANDBOX_PORT", "8100"))
    server = make_server(host, port, runner)
    logging.getLogger("sandbox_runner").info("Listening on %s:%d", host, port)
    server.serve_forever()


if __name__ == "__main__":
    main()
