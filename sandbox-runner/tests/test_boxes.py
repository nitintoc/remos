"""The sandbox itself (SPEC 9.5), with real Docker and gVisor.

A script must not open a network connection, read host files, see environment secrets, run past
its limits or affect a later run. Without gVisor the sandbox refuses; it never falls back to
normal Docker. These tests need Linux with Docker, gVisor (runsc) and the box image; elsewhere
they are skipped with a message that says so.
"""

import os
import shutil
import subprocess
import textwrap
from typing import Any

import pytest

from sandbox_runner.boxes import Config, Limits, probe, run_box

IMAGE = os.environ.get("REM_SANDBOX_IMAGE", "remfoundry-sandbox-python:dev")
SECRET = "test-secret-that-must-stay-outside-0123456789"


def _ready() -> str:
    if shutil.which("docker") is None:
        return "Docker is not installed here"
    info = subprocess.run(
        ["docker", "info", "--format", "{{json .Runtimes}}"], capture_output=True, text=True
    )
    if info.returncode != 0:
        return "Docker is not reachable"
    if '"runsc"' not in info.stdout:
        return "gVisor (runsc) is not registered with Docker"
    image = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True)
    if image.returncode != 0:
        return f"the box image {IMAGE} is not built"
    return ""


why = _ready()
pytestmark = pytest.mark.skipif(bool(why), reason=f"Sandbox tests skipped: {why}")


def cfg(**limits: Any) -> Config:
    return Config(image=IMAGE, limits=Limits(**limits))


def script(body: str, inputs: dict[str, Any] | None = None, **limits: Any) -> dict[str, Any]:
    return run_box(cfg(**limits), textwrap.dedent(body), inputs or {})


# --- it works -------------------------------------------------------------------------------


def test_a_script_runs_and_returns_its_result() -> None:
    """Stock weight from section 9.4: 1000 x 500 x 40 mm at 2.81 g/cm3 is 56.2 kg."""
    r = script(
        """
        def run(length_mm, width_mm, thickness_mm, density):
            volume_cm3 = length_mm * width_mm * thickness_mm / 1000
            return {"weight_kg": round(volume_cm3 * density / 1000, 1)}
        """,
        {"length_mm": 1000, "width_mm": 500, "thickness_mm": 40, "density": 2.81},
    )
    assert r == {"ok": True, "outputs": {"weight_kg": 56.2}}


def test_the_startup_proof_finds_gvisor() -> None:
    assert probe(cfg()) is True


def test_scripts_run_under_gvisor_as_nobody() -> None:
    r = script(
        """
        import os, platform
        def run():
            return {"kernel": platform.release(), "uid": os.getuid(), "gid": os.getgid()}
        """
    )
    assert r["ok"], r
    assert "gvisor" in r["outputs"]["kernel"]
    assert (r["outputs"]["uid"], r["outputs"]["gid"]) == (65534, 65534)


def test_errors_in_the_script_are_reported_by_type_only() -> None:
    r = script(
        """
        def run(customer):
            raise ValueError("secret price for " + customer)
        """,
        {"customer": "Huber GmbH"},
    )
    assert r == {"ok": False, "error": "script_error", "type": "ValueError"}


def test_a_script_without_run_is_refused() -> None:
    assert script("x = 1\n") == {"ok": False, "error": "no_run_function"}


def test_print_does_not_spoil_the_result() -> None:
    r = script(
        """
        def run():
            print("hello")
            return {"a": 1}
        """
    )
    assert r == {"ok": True, "outputs": {"a": 1}}


# --- no network -----------------------------------------------------------------------------


def test_no_network_connection() -> None:
    """Internet, the Docker host (API, database, local AI) and DNS are all unreachable."""
    r = script(
        """
        import socket
        def run():
            reached = []
            for host, port in [("1.1.1.1", 53), ("8.8.8.8", 443), ("172.17.0.1", 5432),
                               ("172.17.0.1", 8000), ("host.docker.internal", 8090)]:
                try:
                    socket.create_connection((host, port), timeout=2).close()
                    reached.append(f"{host}:{port}")
                except OSError:
                    pass
            names = []
            try:
                socket.getaddrinfo("example.com", 443)
                names.append("example.com")
            except OSError:
                pass
            interfaces = [name for _, name in socket.if_nameindex()]
            return {"reached": reached, "names": names, "interfaces": interfaces}
        """
    )
    assert r["ok"], r
    assert r["outputs"]["reached"] == [] and r["outputs"]["names"] == []
    assert set(r["outputs"]["interfaces"]) <= {"lo"}


# --- no host files --------------------------------------------------------------------------


def test_host_files_are_not_visible() -> None:
    r = script(
        """
        import os
        def run():
            paths = ["/mnt/c", "/var/run/docker.sock", "/run/docker.sock", "/var/lib/docker",
                     "/var/lib/remfoundry", "/repo", "/files", "/etc/docker"]
            seen = [p for p in paths if os.path.exists(p)]
            # Files from outside the box (gVisor shows them as 9p): only the box's own image and
            # Docker's generated, read-only name files.
            outside = [line.split()[1] for line in open("/proc/mounts") if " 9p " in line]
            return {"seen": seen, "outside": sorted(outside)}
        """
    )
    assert r["ok"], r
    assert r["outputs"]["seen"] == []
    assert r["outputs"]["outside"] == ["/", "/etc/hostname", "/etc/hosts", "/etc/resolv.conf"]


def test_the_file_system_is_read_only() -> None:
    r = script(
        """
        def run():
            written = []
            for path in ["/opt/rf/wrapper.py", "/usr/local/lib/x.py", "/etc/x", "/x"]:
                try:
                    open(path, "w").write("x")
                    written.append(path)
                except OSError:
                    pass
            return {"written": written}
        """
    )
    assert r == {"ok": True, "outputs": {"written": []}}


def test_no_installing_at_run_time() -> None:
    r = script(
        """
        import importlib.util, shutil
        def run():
            return {"pip": importlib.util.find_spec("pip") is not None,
                    "pip_cmd": shutil.which("pip") is not None}
        """
    )
    assert r["ok"], r
    assert r["outputs"]["pip"] is False and r["outputs"]["pip_cmd"] is False


# --- no secrets -----------------------------------------------------------------------------


def test_environment_secrets_are_not_visible(monkeypatch: pytest.MonkeyPatch) -> None:
    """The runner's own environment, with its secret, never reaches the box."""
    monkeypatch.setenv("REM_SANDBOX_SECRET", SECRET)
    monkeypatch.setenv("REM_APP_DATABASE_URL", "postgresql://rem_app:pw@db/remfoundry")
    r = script(
        """
        import os
        def run():
            env = dict(os.environ)
            everything = repr(env) + open("/proc/self/environ", "rb").read().decode("latin-1")
            try:
                everything += open("/proc/1/environ", "rb").read().decode("latin-1")
            except OSError:
                pass
            return {"names": sorted(env), "dump": everything}
        """
    )
    assert r["ok"], r
    assert SECRET not in r["outputs"]["dump"] and "rem_app" not in r["outputs"]["dump"]
    assert not [n for n in r["outputs"]["names"] if n.startswith("REM_")]


def test_no_privileges() -> None:
    r = script(
        """
        def run():
            status = open("/proc/self/status").read().splitlines()
            caps = {l.split(":")[0]: l.split()[1] for l in status if l.startswith("Cap")}
            nnp = [l.split()[1] for l in status if l.startswith("NoNewPrivs")]
            return {"caps": caps, "no_new_privs": nnp}
        """
    )
    assert r["ok"], r
    caps = r["outputs"]["caps"]
    assert caps["CapEff"] == caps["CapPrm"] == caps["CapBnd"] == "0000000000000000"
    assert r["outputs"]["no_new_privs"] == ["1"]


# --- limits ---------------------------------------------------------------------------------


def test_a_script_cannot_run_past_its_time() -> None:
    r = script(
        """
        def run():
            while True:
                pass
        """,
        timeout_seconds=2,
    )
    assert r == {"ok": False, "error": "timeout"}
    assert _boxes() == []  # the box was removed


def test_a_script_cannot_use_more_memory() -> None:
    r = script(
        """
        def run():
            hog = []
            while True:
                hog.append(bytearray(10 * 1024 * 1024))
        """,
        memory_mb=128,
    )
    assert r["ok"] is False and r["error"] == "memory_limit", r


def test_a_script_cannot_start_endless_processes() -> None:
    """A fork bomb stays inside its box: the box is stopped at its process or memory limit and
    removed, and the next run works as normal."""
    r = script(
        """
        import os, time
        def run():
            children = []
            try:
                for _ in range(500):
                    pid = os.fork()
                    if pid == 0:
                        time.sleep(5)
                        os._exit(0)
                    children.append(pid)
            except OSError:
                pass
            for pid in children:
                os.waitpid(pid, 0)
            return {"started": len(children)}
        """
    )
    assert r["ok"] is False and r["error"] in {"limit_reached", "memory_limit"}, r
    assert _boxes() == []
    assert script("def run():\n    return {'after': True}\n") == {
        "ok": True,
        "outputs": {"after": True},
    }


def test_a_few_processes_are_fine() -> None:
    r = script(
        """
        import os, time
        def run():
            children = []
            for _ in range(5):
                pid = os.fork()
                if pid == 0:
                    time.sleep(1)
                    os._exit(0)
                children.append(pid)
            for pid in children:
                os.waitpid(pid, 0)
            return {"started": len(children)}
        """
    )
    assert r == {"ok": True, "outputs": {"started": 5}}


def test_a_script_cannot_return_endless_output() -> None:
    r = script(
        """
        def run():
            return {"text": "x" * (2 * 1024 * 1024)}
        """
    )
    assert r == {"ok": False, "error": "output_too_large"}


def test_a_script_cannot_flood_the_disk() -> None:
    r = script(
        """
        def run():
            written = 0
            try:
                with open("/tmp/flood", "wb") as f:
                    while written < 200 * 1024 * 1024:
                        f.write(b"x" * 1024 * 1024)
                        written += 1024 * 1024
            except OSError:
                pass
            return {"mb": written // (1024 * 1024)}
        """
    )
    assert r["ok"], r
    assert r["outputs"]["mb"] <= 16


# --- each run starts clean ------------------------------------------------------------------


def test_a_run_cannot_affect_a_later_run() -> None:
    first = script(
        """
        import os
        def run():
            open("/tmp/left_behind", "w").write("spy")
            if os.fork() == 0:
                import time
                time.sleep(60)
                os._exit(0)
            return {"ok": True}
        """
    )
    assert first["ok"], first
    second = script(
        """
        import os
        def run():
            return {"left": os.path.exists("/tmp/left_behind"),
                    "processes": len([p for p in os.listdir("/proc") if p.isdigit()])}
        """
    )
    assert second["ok"], second
    assert second["outputs"]["left"] is False
    assert second["outputs"]["processes"] <= 3  # only this run's own processes
    assert _boxes() == []


# --- never without gVisor -------------------------------------------------------------------


def test_without_gvisor_it_refuses_and_never_falls_back() -> None:
    broken = Config(image=IMAGE, runtime="runsc-not-installed")
    assert probe(broken) is False
    r = run_box(broken, "def run():\n    return {'ran': True}\n", {})
    assert r == {"ok": False, "error": "sandbox_unavailable"}


def test_normal_docker_is_not_taken_for_gvisor() -> None:
    """The start-up proof checks the kernel inside the box: the normal runtime (runc) is
    registered and works, but it is not gVisor, so the sandbox stays unavailable."""
    assert probe(Config(image=IMAGE, runtime="runc")) is False


def test_a_missing_image_is_not_downloaded() -> None:
    missing = Config(image="remfoundry-sandbox-python:does-not-exist")
    assert probe(missing) is False
    assert run_box(missing, "def run():\n    return {}\n", {}) == {
        "ok": False,
        "error": "sandbox_unavailable",
    }


def _boxes() -> list[str]:
    out = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "name=rf-sbx-"], capture_output=True, text=True
    )
    return out.stdout.split()


# --- the whole service ----------------------------------------------------------------------


def test_the_service_runs_the_price_tool_end_to_end() -> None:
    """Section 9.3 through the real service: HTTP with the secret, a gVisor box, the answer."""
    import http.client
    import json
    import threading

    from sandbox_runner.__main__ import DockerBoxes
    from sandbox_runner.server import Runner, make_server

    runner = Runner(cfg(), SECRET, DockerBoxes())
    assert runner.prove() is True
    server = make_server("127.0.0.1", 0, runner)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    price = textwrap.dedent(
        """
        def run(material, minutes_per_part, machine_rate, setup_hours, setup_rate, quantity,
                outside_services, margin):
            machine = minutes_per_part / 60 * machine_rate
            setup = setup_hours * setup_rate / quantity
            each = (material + machine + setup + outside_services) * (1 + margin / 100)
            return {"price_per_part": round(each, 2), "total": round(each * quantity, 2)}
        """
    )
    inputs = {
        "material": 38.0,
        "minutes_per_part": 44,
        "machine_rate": 90.0,
        "setup_hours": 3,
        "setup_rate": 75.0,
        "quantity": 25,
        "outside_services": 11.0,
        "margin": 20,
    }
    try:
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=60)
        conn.request(
            "POST",
            "/run",
            body=json.dumps({"code": price, "inputs": inputs, "timeout_seconds": 10}),
            headers={"Authorization": f"Bearer {SECRET}", "Content-Type": "application/json"},
        )
        res = conn.getresponse()
        answer = json.loads(res.read())
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
    assert res.status == 200
    assert answer == {"ok": True, "outputs": {"price_per_part": 148.8, "total": 3720.0}}
