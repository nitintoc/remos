"""One box per run (SPEC 9.5): a fresh container under gVisor, removed afterwards.

Uses the Docker command line. Every run names the gVisor runtime explicitly, so if gVisor is
missing Docker refuses the run; there is no path to the normal runtime. The image is never
downloaded: it is bundled with the product.
"""

import json
import subprocess
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

PROBE = "import platform\ndef run():\n    return {'kernel': platform.release()}\n"
DOCKER_REFUSED = 125  # docker run itself failed: unknown runtime, missing image, ...
KILLED = 137  # SIGKILL: out of memory inside the box
# Any other failure without an answer: gVisor stopped the box, e.g. at the process limit.


@dataclass(frozen=True)
class Limits:
    timeout_seconds: float = 10
    memory_mb: int = 256
    cpus: float = 1.0
    # Under gVisor this caps everything in the box, gVisor's own threads included: 64 is too
    # tight for gVisor itself (it stops the box with 20 sleeping children). Memory still limits.
    pids: int = 128
    output_bytes: int = 64 * 1024
    tmp_mb: int = 16


@dataclass(frozen=True)
class Config:
    image: str
    runtime: str = "runsc"
    docker: str = "docker"
    limits: Limits = field(default_factory=Limits)


def docker_command(cfg: Config, name: str) -> list[str]:
    lim = cfg.limits
    return [
        cfg.docker,
        "run",
        "--rm",
        "--interactive",
        "--name",
        name,
        f"--runtime={cfg.runtime}",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--tmpfs",
        f"/tmp:rw,noexec,nosuid,nodev,size={lim.tmp_mb}m",  # noqa: S108 - the box's own tmpfs
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--memory={lim.memory_mb}m",
        f"--memory-swap={lim.memory_mb}m",
        f"--cpus={lim.cpus}",
        f"--pids-limit={lim.pids}",
        "--log-driver=none",
        "--hostname=box",
        cfg.image,
    ]


def _remove(cfg: Config, name: str) -> None:
    subprocess.run(
        [cfg.docker, "rm", "--force", name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
        check=False,
    )


def run_box(cfg: Config, code: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Runs the script once. Returns the box's answer, or an error code of the sandbox:
    timeout, memory_limit, limit_reached, output_too_large, script_output_invalid,
    sandbox_unavailable."""
    name = f"rf-sbx-{uuid.uuid4().hex}"
    payload = json.dumps({"code": code, "inputs": inputs}).encode()
    limit = cfg.limits.output_bytes
    try:
        proc = subprocess.Popen(  # noqa: S603 - fixed arguments, no shell
            docker_command(cfg, name),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,  # may hold script text or inputs: never kept
        )
    except OSError:
        return {"ok": False, "error": "sandbox_unavailable"}
    assert proc.stdin is not None and proc.stdout is not None
    stdin, stdout = proc.stdin, proc.stdout
    received: list[bytes] = []

    def feed() -> None:
        try:
            stdin.write(payload)
            stdin.close()
        except OSError:
            pass  # the box ended before reading everything

    def read() -> None:
        received.append(stdout.read(limit + 1))

    writer = threading.Thread(target=feed, daemon=True)
    reader = threading.Thread(target=read, daemon=True)
    writer.start()
    reader.start()
    try:
        reader.join(cfg.limits.timeout_seconds)
        if reader.is_alive():
            return {"ok": False, "error": "timeout"}
        output = received[0] if received else b""
        if len(output) > limit:
            return {"ok": False, "error": "output_too_large"}
        try:
            code_ = proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "timeout"}
    finally:
        if proc.poll() is None:
            proc.kill()
        _remove(cfg, name)
        proc.wait()
        stdout.close()
    if code_ == DOCKER_REFUSED:
        return {"ok": False, "error": "sandbox_unavailable"}
    if code_ == KILLED and not output:
        return {"ok": False, "error": "memory_limit"}
    if code_ != 0 and not output:
        return {"ok": False, "error": "limit_reached"}
    try:
        answer = json.loads(output)
    except ValueError:
        return {"ok": False, "error": "script_output_invalid"}
    if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):  # pyright: ignore[reportUnknownMemberType]
        return {"ok": False, "error": "script_output_invalid"}
    return answer  # pyright: ignore[reportUnknownVariableType]


def probe(cfg: Config) -> bool:
    """Proves that boxes really run under gVisor: the runtime is registered, the bundled image
    is there, and a box reports gVisor's kernel, not the host's."""
    try:
        info = subprocess.run(  # noqa: S603
            [cfg.docker, "info", "--format", "{{json .Runtimes}}"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        image = subprocess.run(  # noqa: S603
            [cfg.docker, "image", "inspect", cfg.image],
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    try:
        runtimes: Any = json.loads(info.stdout) if info.returncode == 0 else {}
    except ValueError:
        return False
    if not isinstance(runtimes, dict) or cfg.runtime not in runtimes or image.returncode != 0:
        return False
    answer = run_box(cfg, PROBE, {})
    kernel = answer.get("outputs", {}).get("kernel", "") if answer.get("ok") else ""
    return isinstance(kernel, str) and "gvisor" in kernel
