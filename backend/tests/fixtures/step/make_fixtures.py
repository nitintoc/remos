"""Makes the STEP files for the CAD analyzer tests (section 9.2). Run with Open CASCADE installed:

    python tests/fixtures/step/make_fixtures.py

The files are committed; rerun only to change them. bearing_bracket.step is a real-world part
and is not made here.
"""

import re
from pathlib import Path

from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopoDS import TopoDS_Compound, TopoDS_Shape

HERE = Path(__file__).resolve().parent
UP = gp_Dir(0, 0, 1)


def write(shape: TopoDS_Shape, name: str) -> Path:
    path = HERE / name
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))
    # Writers put the date and paths in the header; keep the files stable between runs.
    text = path.read_text()
    text = re.sub(r"FILE_NAME\('[^']*','[^']*'", f"FILE_NAME('{name}','2026-12-26T00:00:00'", text)
    path.write_text(text)
    return path


def cut(shape: TopoDS_Shape, tool: TopoDS_Shape) -> TopoDS_Shape:
    return BRepAlgoAPI_Cut(shape, tool).Shape()


def drill(
    shape: TopoDS_Shape, x: float, y: float, z: float, diameter: float, length: float
) -> TopoDS_Shape:
    return cut(
        shape, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), UP), diameter / 2, length).Shape()
    )


def block_with_holes() -> TopoDS_Shape:
    """100 x 60 x 20 mm with four 10 mm through holes: 113.7 cm³ (section 9.2)."""
    shape = BRepPrimAPI_MakeBox(100.0, 60.0, 20.0).Shape()
    for x, y in [(15, 15), (85, 15), (15, 45), (85, 45)]:
        shape = drill(shape, x, y, -1, 10, 22)
    return shape


def main() -> None:
    block = block_with_holes()
    write(block, "block_4_holes.step")

    # Plus one blind hole: 8 mm, 12 mm deep from the top, flat bottom.
    write(drill(block, 50, 30, 8, 8, 13), "block_blind_hole.step")

    # Plus a 12 mm cylinder cut half off the edge: not a hole, must be reported as not recognised.
    write(drill(block, 50, 0, -1, 12, 22), "block_edge_cut.step")

    # A counterbore: 16 mm, 5 mm deep, on top of one of the 10 mm through holes (a stepped hole).
    write(drill(block, 15, 15, 15, 16, 6), "block_counterbore.step")

    # Two separate bodies of 10 mm cubes: an assembly.
    builder, both = BRep_Builder(), TopoDS_Compound()
    builder.MakeCompound(both)
    builder.Add(both, BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape())
    builder.Add(both, BRepPrimAPI_MakeBox(gp_Pnt(30, 0, 0), 10.0, 10.0, 10.0).Shape())
    write(both, "two_bodies.step")

    # A 4 x 2 x 1 inch box: written in millimetres, then the length unit is changed to inches,
    # so the numbers in the file are inches (the writer's own unit setting was ignored).
    inch = write(BRepPrimAPI_MakeBox(4.0, 2.0, 1.0).Shape(), "box_inch.step")
    text = inch.read_text()
    unit = re.search(
        r"#(\d+) = \( LENGTH_UNIT\(\) NAMED_UNIT\(\*\) SI_UNIT\(\.MILLI\.,\.METRE\.\) \);", text
    )
    assert unit, "length unit not found"
    n = int(max(re.findall(r"#(\d+)", text), key=int))
    text = text.replace(
        unit.group(0),
        f"#{unit.group(1)} = ( CONVERSION_BASED_UNIT('INCH',#{n + 1}) LENGTH_UNIT() "
        f"NAMED_UNIT(#{n + 3}) );",
    )
    extra = (
        f"#{n + 1} = LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#{n + 2});\n"
        f"#{n + 2} = ( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n"
        f"#{n + 3} = DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.);\n"
    )
    inch.write_text(
        text.replace("ENDSEC;\nEND-ISO-10303-21;", extra + "ENDSEC;\nEND-ISO-10303-21;")
    )

    # A damaged file: the block, cut off in the middle.
    data = (HERE / "block_4_holes.step").read_bytes()
    (HERE / "damaged.step").write_bytes(data[: len(data) // 2])


if __name__ == "__main__":
    main()
