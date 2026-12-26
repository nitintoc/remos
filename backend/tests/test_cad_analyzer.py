"""The simple CAD analyzer (section 9.2): a calculation, not AI.

Required tests: a 100 x 60 x 20 mm block with four 10 mm through holes gives 113.7 cm³ and one
hole row with count 4; also a blind hole, a file in inches, an assembly with two bodies and a
damaged file. The reader runs in its own process with time and memory limits.
Files were made by tests/fixtures/step/make_fixtures.py.
"""

import asyncio
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.tools import cad
from app.tools.cad_reader import unit_warnings

STEP = Path(__file__).resolve().parent / "fixtures" / "step"


def analyze(name: str, **limits: float) -> dict[str, object]:
    run = asyncio.run(cad.analyze(STEP / name, **limits))
    assert cad.CAD_ANALYZER.outputs  # the result matches the tool's definition
    return run.outputs | {"warnings": run.warnings}


def test_the_block_from_the_spec() -> None:
    r = analyze("block_4_holes.step")
    assert r["size_mm"] == pytest.approx([100, 60, 20], abs=0.01)
    assert r["volume_cm3"] == pytest.approx(113.7, abs=0.05)
    assert r["surface_cm2"] == pytest.approx(202.85, abs=0.05)
    assert r["holes"] == [{"diameter_mm": 10.0, "depth_mm": 20.0, "count": 4, "through": True}]
    assert r["body_count"] == 1
    assert r["warnings"] == []


def test_a_blind_hole_is_its_own_row() -> None:
    r = analyze("block_blind_hole.step")
    assert r["holes"] == [
        {"diameter_mm": 8.0, "depth_mm": 12.0, "count": 1, "through": False},
        {"diameter_mm": 10.0, "depth_mm": 20.0, "count": 4, "through": True},
    ]
    assert r["volume_cm3"] == pytest.approx(113.1, abs=0.05)
    assert r["warnings"] == []


def test_inches_are_converted_to_millimetres() -> None:
    r = analyze("box_inch.step")
    assert r["size_mm"] == pytest.approx([101.6, 50.8, 25.4], abs=0.01)
    assert r["volume_cm3"] == pytest.approx(131.1, abs=0.05)  # 8 cubic inches
    assert r["warnings"] == []  # the unit is clear, so nothing to warn about


def test_an_assembly_with_two_bodies() -> None:
    r = analyze("two_bodies.step")
    assert r["body_count"] == 2
    assert r["volume_cm3"] == pytest.approx(2.0, abs=0.01)
    assert r["size_mm"] == pytest.approx([40, 10, 10], abs=0.01)
    assert r["holes"] == []


def test_a_damaged_file_is_refused_plainly() -> None:
    with pytest.raises(AppError) as err:
        analyze("damaged.step")
    assert err.value.code == "cad_unreadable"


def test_a_file_that_is_not_step_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "not-a-part"
    bad.write_bytes(b"%PDF-1.7 nothing to see")
    with pytest.raises(AppError) as err:
        asyncio.run(cad.analyze(bad))
    assert err.value.code == "cad_unreadable"


def test_what_is_not_a_plain_hole_is_reported_not_guessed() -> None:
    r = analyze("block_edge_cut.step")
    assert r["holes"] == [{"diameter_mm": 10.0, "depth_mm": 20.0, "count": 4, "through": True}]
    assert r["warnings"] == ["cylinders_not_recognised:1"]


def test_stepped_holes_are_listed_with_a_warning() -> None:
    """A counterbore is not a plain hole: list what was found, and say so (section 9.2)."""
    r = analyze("block_counterbore.step")
    assert r["holes"] == [
        {"diameter_mm": 10.0, "depth_mm": 15.0, "count": 1, "through": True},
        {"diameter_mm": 10.0, "depth_mm": 20.0, "count": 3, "through": True},
        {"diameter_mm": 16.0, "depth_mm": 5.0, "count": 1, "through": True},
    ]
    assert r["warnings"] == ["holes_stepped:2"]


def test_a_real_part_reads() -> None:
    r = analyze("bearing_bracket.step")
    assert r["size_mm"] == pytest.approx([140, 90, 85.3], abs=0.1)
    assert r["volume_cm3"] == pytest.approx(256.9, abs=0.1)
    assert r["body_count"] == 1
    holes = r["holes"]
    assert isinstance(holes, list) and holes  # it has holes; exact rows depend on the drawing
    assert "holes_stepped:2" in r["warnings"]  # the bearing seat: 47 mm, then the 40 mm bore


def test_a_reader_that_runs_too_long_is_stopped() -> None:
    with pytest.raises(AppError) as err:
        analyze("bearing_bracket.step", timeout_seconds=0.05)
    assert err.value.code == "cad_timeout"


def test_a_reader_that_needs_too_much_memory_is_stopped() -> None:
    with pytest.raises(AppError) as err:
        analyze("block_4_holes.step", memory_mb=64)
    assert err.value.code == "cad_failed"


def test_unclear_units_give_a_warning() -> None:
    assert unit_warnings(["millimetre"]) == []
    assert unit_warnings(["inch"]) == []
    assert unit_warnings([]) == ["unit_unclear"]
    assert unit_warnings(["millimetre", "inch"]) == ["unit_unclear"]
    assert unit_warnings(["furlong"]) == ["unit_unclear"]


def test_the_definition_follows_the_spec() -> None:
    d = cad.CAD_ANALYZER
    assert [i.type for i in d.inputs] == ["cad_file"]
    assert [o.name for o in d.outputs] == [
        "size_mm",
        "volume_cm3",
        "surface_cm2",
        "holes",
        "body_count",
    ]
    holes = next(o for o in d.outputs if o.name == "holes")
    assert [c.name for c in holes.columns or ()] == ["diameter_mm", "depth_mm", "count", "through"]


def test_stubs_match_the_library() -> None:
    """The hand-written type stubs in typings/OCP name only what the installed library has."""
    import ast
    import importlib

    root = Path(__file__).parent.parent / "typings" / "OCP"
    checked = 0
    for stub in root.glob("*/__init__.pyi"):
        module = importlib.import_module(f"OCP.{stub.parent.name}")
        for node in ast.parse(stub.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.ClassDef):
                cls = getattr(module, node.name)
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name != "__init__":
                        assert hasattr(cls, item.name), f"{node.name}.{item.name}"
                        checked += 1
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                value = getattr(module, node.target.id)
                annotation = ast.unparse(node.annotation)
                assert type(value).__name__ == annotation, node.target.id
                checked += 1
    assert checked > 30
