"""The background worker (SPEC 4): same code as the API, runs workflows from the queue.

    python -m app.workflows.worker

It registers the workflows, starts DBOS (which resumes anything a crash interrupted) and then
takes work from the queue until it is stopped. The API never runs workflows itself.
"""

import importlib
import logging
import signal
import threading
from collections.abc import Sequence
from types import FrameType

from dbos import DBOS

from app.workflows import engine, runner

log = logging.getLogger(__name__)

# Modules whose import registers workflows with DBOS.
WORKFLOW_MODULES: tuple[str, ...] = ("app.gate.execution", "app.workflows.runner")


def run(extra_modules: Sequence[str] = (), concurrency: int = 4) -> None:
    for name in (*WORKFLOW_MODULES, *extra_modules):
        importlib.import_module(name)
    runner.ENV = runner.configured_env()  # the AI and tools the runs use
    DBOS(config=engine.config())
    DBOS.launch()
    DBOS.register_queue(engine.QUEUE, worker_concurrency=concurrency)
    stop = threading.Event()

    def on_signal(_number: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    log.info("Worker ready")
    stop.wait()
    DBOS.destroy()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
