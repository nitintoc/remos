"""Every protection from SPEC 9.5 is in the box command, so none can disappear unnoticed.
Runs anywhere: it only builds the command."""

from sandbox_runner.boxes import Config, Limits, docker_command


def test_the_box_command_has_every_protection() -> None:
    cfg = Config(image="img:1", limits=Limits(memory_mb=256, cpus=1.0, pids=128, tmp_mb=16))
    cmd = docker_command(cfg, "rf-sbx-1")
    assert cmd[:2] == ["docker", "run"] and cmd[-1] == "img:1"
    flags = set(cmd[2:-1])
    for flag in [
        "--rm",  # removed afterwards
        "--runtime=runsc",  # gVisor, always named: no fallback to the normal runtime
        "--pull=never",  # bundled image only, never downloaded
        "--network=none",  # no network
        "--read-only",  # read-only file system
        "--user=65534:65534",  # not root
        "--cap-drop=ALL",  # no capabilities
        "--security-opt=no-new-privileges",
        "--memory=256m",
        "--memory-swap=256m",  # no swap on top of the memory limit
        "--cpus=1.0",
        "--pids-limit=128",
        "--log-driver=none",  # script output is never kept in Docker's logs
    ]:
        assert flag in flags, flag
    assert "/tmp:rw,noexec,nosuid,nodev,size=16m" in flags
    for forbidden in ["--privileged", "--network=host", "-v", "--volume", "--mount", "-e", "--env"]:
        assert forbidden not in flags, forbidden
