"""The picture of the part on the review screen (SPEC 11.4 "Review a decision", decision 0025).

The STEP file is untrusted: it is turned into triangles by the same reader process as the CAD
analyzer, with the same time and memory limits. The holes the analyzer recognises are marked, so
the screen can show the critical feature. Files were made by tests/fixtures/step/make_fixtures.py.
"""

import asyncio
import math
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.core.errors import AppError
from app.tools import cad
from tests.people import new_shop
from tests.test_cad_api import upload
from tests.test_runner import Shop, make_shop

STEP = Path(__file__).resolve().parent / "fixtures" / "step"
AXES = [(15, 15), (85, 15), (15, 45), (85, 45)]  # the block's four holes


def view(name: str, **limits: Any) -> dict[str, Any]:
    return asyncio.run(cad.part_view(STEP / name, **limits))


def _points(v: dict[str, Any], start: int, count: int) -> list[tuple[float, float, float]]:
    p, idx = v["positions"], v["index"][start : start + count]
    return [(p[3 * i], p[3 * i + 1], p[3 * i + 2]) for i in idx]


def test_the_block_has_its_size_and_its_four_holes_marked() -> None:
    v = view("block_4_holes.step")
    p = v["positions"]
    xs, ys, zs = p[0::3], p[1::3], p[2::3]
    size = sorted([max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)], reverse=True)
    assert size == pytest.approx([100, 60, 20], abs=0.01)
    assert len(v["index"]) % 3 == 0 and max(v["index"]) < len(p) // 3

    [row] = v["holes"]
    assert row | {"ranges": None} == {
        "diameter_mm": 10.0,
        "depth_mm": 20.0,
        "count": 4,
        "through": True,
        "ranges": None,
    }
    marked = [pt for start, count in row["ranges"] for pt in _points(v, start, count)]
    assert marked
    # Every marked point lies on the wall of one of the four holes, and every hole is marked.
    near: set[tuple[int, int]] = set()
    for x, y, _ in marked:
        axis = min(AXES, key=lambda a: math.hypot(x - a[0], y - a[1]))
        assert math.hypot(x - axis[0], y - axis[1]) == pytest.approx(5, abs=0.05)
        near.add(axis)
    assert near == set(AXES)


def test_a_blind_hole_is_its_own_marked_row() -> None:
    v = view("block_blind_hole.step")
    rows = {(h["diameter_mm"], h["through"]): h for h in v["holes"]}
    assert set(rows) == {(8.0, False), (10.0, True)}
    assert all(h["ranges"] for h in v["holes"])


def test_a_damaged_file_is_refused_plainly() -> None:
    with pytest.raises(AppError) as err:
        view("damaged.step")
    assert err.value.code == "cad_unreadable"


def test_the_reader_limits_still_apply() -> None:
    with pytest.raises(AppError) as err:
        view("bearing_bracket.step", timeout_seconds=0.01)
    assert err.value.code == "cad_timeout"


def test_a_part_too_detailed_to_show_says_so() -> None:
    with pytest.raises(AppError) as err:
        view("bearing_bracket.step", max_triangles=50)
    assert err.value.code == "part_too_detailed"


# --- over HTTP: the part of a run's request ----------------------------------------------------


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path]:
    monkeypatch.setenv("REM_FILE_STORE_DIR", str(tmp_path))
    config.get_settings.cache_clear()
    yield tmp_path
    config.get_settings.cache_clear()


def _run_with(shop: Shop, cad_file: str | None) -> str:
    body: dict[str, Any] = {
        "run_id": str(uuid.uuid4()),
        "mode": "live",
        "request": {"text": "Angebot bitte", "sender": "a@b.example", "cad_file": cad_file},
    }
    r = shop.client.post(f"/api/workflows/{shop.lineage}/runs", json=body)
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_the_review_screen_gets_the_part_of_the_request(client: TestClient, store: Path) -> None:
    shop = make_shop(client)
    file_id = upload(client, "LP-30.step", (STEP / "block_4_holes.step").read_bytes())
    run_id = _run_with(shop, file_id)

    first = client.get(f"/api/runs/{run_id}/part")
    assert first.status_code == 200, first.text
    assert first.headers["content-type"].startswith("application/json")
    assert first.headers["x-content-type-options"] == "nosniff"
    [row] = first.json()["holes"]
    assert row["count"] == 4 and row["ranges"]

    # Made once per file content, kept in the shop's own folder under the content's hash.
    [kept] = list(store.rglob("*.partview"))
    assert kept.parent.name == "derived" and kept.parent.parent.name == str(shop.org)
    assert "LP-30" not in str(kept)
    assert client.get(f"/api/runs/{run_id}/part").content == first.content

    new_shop(client)  # someone of another shop
    assert client.get(f"/api/runs/{run_id}/part").status_code == 404


def test_a_request_without_a_part_has_no_picture(client: TestClient, store: Path) -> None:
    shop = make_shop(client)
    found = client.get(f"/api/runs/{_run_with(shop, None)}/part")
    assert found.status_code == 404 and found.json()["error"]["code"] == "no_part"
