"""The installed package is wired as tested (M2 step 10, decisions 0006 and 0019).

Read from the package files, like the boundary checks: the API finds the bundled AI, the AI
starts with the settings the model comparison used (image reader, context, reasoning off), the
dev setup matches, and setup stops instead of keeping another installed version.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "installer/image/rootfs/opt/remfoundry"
AI_FLAGS = ['"--mmproj", "/models/mmproj.gguf"', '"-c", "8192"', '"--reasoning", "off"']


def services(path: Path) -> dict[str, str]:
    text = path.read_text("utf-8")
    body = text.split("\nservices:\n", 1)[1].split("\nvolumes:\n", 1)[0].split("\nnetworks:\n")[0]
    return {b.split(":", 1)[0].strip(): b for b in re.split(r"\n(?=  [a-z][a-z-]*:)", body)}


def test_the_api_finds_the_bundled_ai_and_it_starts_as_tested() -> None:
    package = services(PACKAGE / "compose.yaml")
    assert "REM_LOCAL_AI_URL: http://local-ai:8080" in package["api"]
    ai = " ".join(package["local-ai"].split())
    for flag in AI_FLAGS:
        assert flag in ai, flag
    assert not re.search(r"\n    ports:", package["local-ai"])  # only the API calls it
    dev = " ".join(services(REPO / "deploy/dev/compose.yaml")["local-ai"].split())
    for flag in AI_FLAGS:
        assert flag in dev, flag  # development runs the AI the way the package does


def test_local_ai_starts_only_with_the_model_and_its_image_reader() -> None:
    start = (PACKAGE / "bin/start.sh").read_text("utf-8")
    assert '[ -f "$state/models/model.gguf" ] && [ -f "$state/models/mmproj.gguf" ]' in start
    install = (REPO / "installer/windows/scripts/install-distro.ps1").read_text("utf-8")
    assert "models\\mmproj.gguf" in install and "models\\model.gguf" in install
    setup = (REPO / "installer/windows/remfoundry.iss").read_text("utf-8")
    assert 'DestName: "mmproj.gguf"' in setup and '-Mmproj ""{app}\\mmproj.gguf""' in setup


def test_the_worker_reads_files_and_keys_but_can_change_neither() -> None:
    """Decision 0024 (approved by the product owner): runs need the request's file, the sandbox,
    the AI and outside AI keys. Files and keys are mounted read-only, so the worker can never
    store a key or change a file. No ports, no migrator password, no Docker."""
    worker = services(PACKAGE / "compose.yaml")["worker"]
    assert "image: remfoundry/api:${REM_VERSION:?}" in worker
    assert '["python", "-m", "app.workflows.worker"]' in worker
    assert "rem_app:${REM_APP_PASSWORD}" in worker and "MIGRATOR" not in worker
    assert "migrate: { condition: service_completed_successfully }" in worker
    assert "\n    ports:" not in worker  # no way in
    mounts = re.findall(r"^      - (\S+)", worker.split("\n    volumes:\n", 1)[1], re.MULTILINE)
    assert sorted(mounts) == [
        "files:/var/lib/remfoundry/files:ro",
        "secrets:/var/lib/remfoundry/secrets:ro",
    ]
    assert "networks: [default, sandbox, mail]" in worker
    assert "docker.sock" not in worker


def test_the_test_mailbox_is_shut_in_and_never_goes_online() -> None:
    """Decision 0021: only the worker reaches Mailpit; it has no ports, no way out, and never
    checks for new versions. Emails to the same action are kept once."""
    package = services(PACKAGE / "compose.yaml")
    mailpit = package["mailpit"]
    assert "networks: [mail]" in mailpit and not re.search(r"\n    ports:", mailpit)
    assert 'MP_DISABLE_VERSION_CHECK: "true"' in mailpit
    assert 'MP_IGNORE_DUPLICATE_IDS: "true"' in mailpit
    for option in ("RELAY", "FORWARD", "WEBHOOK", "SPAMASSASSIN", "RSPAMD"):
        assert option not in mailpit, option  # the options that would contact outside
    reaching = [name for name, b in package.items() if "mail]" in b and name != "mailpit"]
    assert reaching == ["worker"], reaching
    text = (PACKAGE / "compose.yaml").read_text("utf-8")
    assert re.search(r"\n  mail:\n    internal: true", text)
    dev = services(REPO / "deploy/dev/compose.yaml")["mailpit"]
    assert 'MP_DISABLE_VERSION_CHECK: "true"' in dev and "127.0.0.1:1025:1025" in dev
    build = (REPO / "installer/build-image.sh").read_text("utf-8")
    assert "axllent/mailpit:v1.35.1" in build and "mailpit.tar" in build


def test_setup_stops_when_another_version_is_installed() -> None:
    setup = (REPO / "installer/windows/remfoundry.iss").read_text("utf-8")
    first = setup.index("function InitializeSetup")
    check = setup.index("check-installed.ps1", first)
    assert check < setup.index("check-pc.ps1", first)  # before anything else is asked
    assert "= 2 then" in setup[check : check + 300] and "Result := False" in setup[check:]
    script = (REPO / "installer/windows/scripts/check-installed.ps1").read_text("utf-8")
    assert "if ($installed -eq $Version) { Write-Result '' 0 }" in script  # repair is allowed
    assert script.rstrip().endswith("2")  # any other version: stop
    assert "delete its data" in script  # says plainly what to do


def test_files_that_run_inside_linux_have_linux_line_endings() -> None:
    """A start script saved with Windows line endings does not run, and the package would not
    come up (found while building 0.2.0-m2). build-image.sh refuses such files too."""
    roots = [PACKAGE.parent.parent.parent, REPO / "installer/containers", REPO / "doc-reader"]
    found = [
        str(p.relative_to(REPO))
        for root in roots
        for p in root.rglob("*")
        if p.is_file()
        and (
            p.suffix in {".sh", ".yaml", ".service", ".conf", ".sql"}
            or "Dockerfile" in p.name
            or root == roots[0]
        )
        and b"\r" in p.read_bytes()
    ]
    assert found == [], found


LOCAL_AI_DIGEST = "sha256:39d531ef01cf30b251ab62fcab590bd8476e8a47f03f371ac6b0830859759365"


def test_the_local_ai_program_is_pinned_to_the_build_that_was_tested() -> None:
    """M3 step 8: the tag "server" moves with every upstream build, so each package build could
    pick up a different AI program without anyone noticing. The build downloads one exact build
    (b13719, shipped in 0.2.0-m2 and tested on the new laptop) by its digest and saves it under
    its own tag; the installed package starts that tag and never looks online."""
    build = (REPO / "installer/build-image.sh").read_text("utf-8")
    assert f"ghcr.io/ggml-org/llama.cpp@{LOCAL_AI_DIGEST}" in build
    assert "ghcr.io/ggml-org/llama.cpp:server-b13719" in build
    assert "llama.cpp:server " not in build and "llama.cpp:server)" not in build
    package = services(PACKAGE / "compose.yaml")["local-ai"]
    assert re.search(r"\n    image: ghcr\.io/ggml-org/llama\.cpp:server-b13719[ \n]", package)
    dev = services(REPO / "deploy/dev/compose.yaml")["local-ai"]
    assert f"\n    image: ghcr.io/ggml-org/llama.cpp@{LOCAL_AI_DIGEST} " in dev  # the same build
