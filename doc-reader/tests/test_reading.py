"""Checking the child's answer, the model proof and the child process limits, without Docling."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from doc_reader import reading
from doc_reader.reading import Limits, _checked, models_intact, read_file


def ok(blocks: list[Any], **extra: Any) -> dict[str, Any]:
    return {"ok": True, "pages": 2, "read_pages": 2, "truncated": False, "blocks": blocks, **extra}


def test_a_good_answer_passes_through() -> None:
    answer = _checked(
        ok([{"page": 1, "to_page": 3, "text": "PO-4471"}, {"page": None, "text": "x"}]), Limits()
    )
    assert answer == {
        "pages": 2,
        "read_pages": 2,
        "truncated": False,
        "text_cut": False,
        "blocks": [
            {"page": 1, "to_page": 3, "text": "PO-4471"},
            {"page": None, "to_page": None, "text": "x"},
        ],
    }


@pytest.mark.parametrize(
    "raw",
    [
        None,
        [],
        "text",
        {"ok": True},
        ok("not a list"),
        ok([{"page": "1", "text": "x"}]),
        ok([{"page": 1, "text": 5}]),
        ok([{"page": True, "text": "x"}]),
        ok([{"page": 1, "to_page": "2", "text": "x"}]),
        ok(["x"]),
        {"ok": False, "error": "Traceback: secret path /x"},
    ],
)
def test_anything_else_is_read_failed(raw: Any) -> None:
    assert _checked(raw, Limits()) == {"error": "read_failed"}


@pytest.mark.parametrize("code", sorted(reading.ERRORS))
def test_known_errors_pass_through(code: str) -> None:
    assert _checked({"ok": False, "error": code}, Limits()) == {"error": code}


def test_text_is_cut_at_the_limit_and_says_so() -> None:
    blocks = [{"page": 1, "text": "a" * 6}, {"page": 2, "text": "b" * 6}, {"page": 3, "text": "c"}]
    answer = _checked(ok(blocks), Limits(max_text_chars=10))
    assert [(b["page"], b["text"]) for b in answer["blocks"]] == [(1, "aaaaaa"), (2, "bbbb")]
    assert answer["text_cut"] is True


def test_truncated_pages_are_reported() -> None:
    answer = _checked(
        ok([{"page": 1, "text": "x"}], pages=60, read_pages=50, truncated=True), Limits()
    )
    assert (answer["pages"], answer["read_pages"], answer["truncated"]) == (60, 50, True)


def write_models(tmp_path: Path) -> tuple[Path, Path]:
    models = tmp_path / "models"
    (models / "layout").mkdir(parents=True)
    files = {"layout/model.safetensors": b"weights", "dict.txt": b"abc"}
    lines = []
    for name, data in files.items():
        (models / name).write_bytes(data)
        lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
    checksums = tmp_path / "models.sha256"
    checksums.write_text("\n".join(lines) + "\n")
    return models, checksums


def test_models_are_intact_only_with_every_file_matching(tmp_path: Path) -> None:
    models, checksums = write_models(tmp_path)
    assert models_intact(models, checksums)
    (models / "dict.txt").write_bytes(b"abd")
    assert not models_intact(models, checksums)
    (models / "dict.txt").unlink()
    assert not models_intact(models, checksums)
    assert not models_intact(models, tmp_path / "missing.sha256")
    (tmp_path / "empty.sha256").write_text("")
    assert not models_intact(models, tmp_path / "empty.sha256")


def test_a_checksum_list_cannot_point_outside_the_models(tmp_path: Path) -> None:
    models, _ = write_models(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"x")
    bad = tmp_path / "bad.sha256"
    bad.write_text(f"{hashlib.sha256(b'x').hexdigest()}  ../outside.txt\n")
    assert not models_intact(models, bad)


def test_an_unknown_kind_is_not_read(tmp_path: Path) -> None:
    assert read_file("exe", b"MZ", tmp_path, Limits()) == {"error": "unreadable"}


def fake_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    """Replaces doc_reader.child with a small script, to test the process handling."""
    package = tmp_path / "fake" / "doc_reader"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "child.py").write_text(body)
    real_run = reading.subprocess.run

    def run(cmd: list[str], **kwargs: Any) -> Any:
        kwargs["env"] = {**kwargs["env"], "PYTHONPATH": str(tmp_path / "fake")}
        return real_run([cmd[0], *cmd[2:]], **kwargs)  # without -I, so PYTHONPATH applies

    monkeypatch.setattr(reading.subprocess, "run", run)


def test_the_child_gets_no_secrets_and_is_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REM_READER_SECRET", "s" * 40)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example")
    fake_child(
        tmp_path,
        monkeypatch,
        (
            "import json, os, sys\n"
            "env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}\n"
            "name = os.path.basename(sys.argv[1])\n"
            "json.dump({'ok': True, 'pages': 1, 'read_pages': 1, 'truncated': False,\n"
            "  'blocks': [{'page': 1,\n"
            "    'text': json.dumps([env, name, sys.argv[3], sys.argv[4]])}]},\n"
            "  open(sys.argv[2], 'w'))\n"
        ),
    )
    answer = read_file("pdf", b"%PDF", tmp_path / "models", Limits(max_pages=7))
    env, name, pages, kind = json.loads(answer["blocks"][0]["text"])
    assert "REM_READER_SECRET" not in env and "HTTPS_PROXY" not in env
    assert env["HF_HUB_OFFLINE"] == "1" and env["TRANSFORMERS_OFFLINE"] == "1"
    assert env["DOCLING_ARTIFACTS_PATH"] == str(tmp_path / "models")
    assert name == "document.pdf"  # never the user's file name
    assert (pages, kind) == ("7", "pdf")


def test_a_child_past_its_time_is_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_child(tmp_path, monkeypatch, "import time\ntime.sleep(30)\n")
    assert read_file("pdf", b"%PDF", tmp_path, Limits(timeout_seconds=1)) == {
        "error": "read_timeout"
    }


def test_a_child_that_dies_is_read_failed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_child(tmp_path, monkeypatch, "import os\nos.kill(os.getpid(), 9)\n")
    assert read_file("pdf", b"%PDF", tmp_path, Limits()) == {"error": "read_failed"}
