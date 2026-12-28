"""Reads a STEP file and measures it (section 9.2). Runs as its own process:

    python -I cad_reader.py <step file> <result file>
    python -I cad_reader.py <step file> <result file> view <max triangles>

The second form makes the picture of the part for the review screen (decision 0025).

Standalone on purpose: it imports only the standard library and Open CASCADE, so the
untrusted file is parsed in a process that holds no app code, settings or secrets. The parent
sets time and memory limits and reads the result file. Open CASCADE prints its own messages to
stdout; the parent discards them, which also keeps file content out of the logs.

Warnings are codes ("code" or "code:count"); the interface turns them into words.
"""

import json
import math
import sys
from collections import Counter
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier

KNOWN_UNITS = {
    "millimetre",
    "millimeter",
    "centimetre",
    "centimeter",
    "metre",
    "meter",
    "inch",
    "foot",
}
FULL_TURN = 2 * math.pi - 1e-3


def unit_warnings(names: list[str]) -> list[str]:
    """Open CASCADE converts to millimetres. Warns when the file does not say clearly what unit
    it used."""
    distinct = {n.strip().lower() for n in names if n.strip()}
    if len(distinct) != 1 or not distinct <= KNOWN_UNITS:
        return ["unit_unclear"]
    return []


def _at(line: tuple[float, ...], t: float) -> tuple[float, float, float]:
    """The point at position t on an axis line (direction, then a point on it)."""
    return (line[3] + t * line[0], line[4] + t * line[1], line[5] + t * line[2])


def _is_air(classifier: "BRepClass3d_SolidClassifier", p: tuple[float, float, float]) -> bool:
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_OUT

    classifier.Perform(gp_Pnt(*p), 1e-6)
    return classifier.State() == TopAbs_OUT


def _open_end(
    classifier: "BRepClass3d_SolidClassifier",
    line: tuple[float, ...],
    t: float,
    outward: float,
    radius: float,
) -> bool:
    """Air just past the end of the cylinder, and further out: the hole opens there."""
    near, far = 0.05, max(radius, 1.0)
    return _is_air(classifier, _at(line, t + outward * near)) and _is_air(
        classifier, _at(line, t + outward * far)
    )


def _read(path: str) -> "tuple[Any, list[str], list[Any]] | dict[str, Any]":
    """The file's shape, its length units and its solids, or the error to report."""
    from OCP.collections import Sequence_TCollection_AsciiString
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    reader = STEPControl_Reader()
    if reader.ReadFile(path) != IFSelect_RetDone:
        return {"ok": False, "error": "cad_unreadable"}
    lengths = Sequence_TCollection_AsciiString()
    reader.FileUnits(
        lengths, Sequence_TCollection_AsciiString(), Sequence_TCollection_AsciiString()
    )
    units = [lengths.Value(i).ToCString() for i in range(1, lengths.Length() + 1)]
    if reader.TransferRoots() == 0:
        return {"ok": False, "error": "cad_unreadable"}
    shape = reader.OneShape()
    if shape.IsNull():
        return {"ok": False, "error": "cad_unreadable"}
    solids: list[Any] = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        solids.append(TopoDS.Solid(explorer.Current()))
        explorer.Next()
    if not solids:
        return {"ok": False, "error": "cad_no_solid"}
    return shape, units, solids


def _holes(solid: Any) -> dict[str, Any]:
    """The plain cylindrical holes of one solid: each with its row (diameter, depth, through),
    its axis and the faces that make it; plus what was not recognised or is uncertain."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    groups: dict[tuple[float, ...], dict[str, Any]] = {}
    faces = TopExp_Explorer(solid, TopAbs_FACE)
    while faces.More():
        face = TopoDS.Face(faces.Current())
        faces.Next()
        surface = BRepAdaptor_Surface(face)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cylinder = surface.Cylinder()
        axis = cylinder.Axis()
        d, o = axis.Direction(), axis.Location()
        # One direction per axis line; rounding first so that -1e-17 counts as 0.
        dx, dy, dz = (round(c, 9) + 0.0 for c in (d.X(), d.Y(), d.Z()))
        flipped = (dx, dy, dz) < (0.0, 0.0, 0.0)
        if flipped:
            dx, dy, dz = -dx, -dy, -dz
        # The point of the axis line closest to the origin identifies the line.
        t0 = o.X() * dx + o.Y() * dy + o.Z() * dz
        px, py, pz = o.X() - t0 * dx, o.Y() - t0 * dy, o.Z() - t0 * dz
        radius = cylinder.Radius()
        key = tuple(round(v, 3) for v in (dx, dy, dz, px, py, pz, radius))
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
        # v runs along the face's own axis; convert to positions on the shared line.
        sign = -1.0 if flipped else 1.0
        ends = [t0 + sign * v0, t0 + sign * v1]
        g = groups.setdefault(key, {"turn": 0.0, "lo": math.inf, "hi": -math.inf, "faces": []})
        g["turn"] += u1 - u0
        g["lo"], g["hi"] = min(g["lo"], *ends), max(g["hi"], *ends)
        g["line"] = (dx, dy, dz, px, py, pz, radius)
        g["faces"].append(face)

    classifier = BRepClass3d_SolidClassifier(solid)
    found: list[dict[str, Any]] = []
    not_recognised = uncertain = 0
    for g in groups.values():
        line: tuple[float, ...] = g["line"][:6]
        radius: float = g["line"][6]
        if g["turn"] < FULL_TURN:
            not_recognised += 1  # part of a cylinder: a round, slot or arc
            continue
        if not _is_air(classifier, _at(line, (g["lo"] + g["hi"]) / 2)):
            continue  # a full cylinder with material inside: a shaft or boss, not a hole
        open_lo = _open_end(classifier, line, g["lo"], -1, radius)
        open_hi = _open_end(classifier, line, g["hi"], 1, radius)
        if not (open_lo or open_hi):
            uncertain += 1  # closed at both ends: a void, or something we do not understand
            continue
        row = (round(2 * radius, 2), round(g["hi"] - g["lo"], 2), open_lo and open_hi)
        found.append({"row": row, "line": line, "lo": g["lo"], "hi": g["hi"], "faces": g["faces"]})

    # Holes on the same axis that touch are one stepped hole (a counterbore or a seat).
    stepped = 0
    for i, h in enumerate(found):
        if any(
            j != i
            and all(abs(a - b) < 1e-3 for a, b in zip(h["line"], o["line"], strict=True))
            and (abs(h["lo"] - o["hi"]) < 0.01 or abs(h["hi"] - o["lo"]) < 0.01)
            for j, o in enumerate(found)
        ):
            stepped += 1
    return {
        "found": found,
        "not_recognised": not_recognised,
        "uncertain": uncertain,
        "stepped": stepped,
    }


def _rows(counter: "Counter[tuple[float, float, bool]]") -> list[dict[str, Any]]:
    return [
        {"diameter_mm": d, "depth_mm": depth, "count": n, "through": through}
        for (d, depth, through), n in sorted(counter.items())
    ]


def measure(path: str) -> dict[str, Any]:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    read = _read(path)
    if isinstance(read, dict):
        return read
    shape, units, solids = read

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    volume_mm3 = props.Mass()
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, props)
    surface_mm2 = props.Mass()
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box, False)
    lo, hi = box.CornerMin(), box.CornerMax()
    size = sorted([hi.X() - lo.X(), hi.Y() - lo.Y(), hi.Z() - lo.Z()], reverse=True)

    holes: Counter[tuple[float, float, bool]] = Counter()
    not_recognised = uncertain = stepped = 0
    for solid in solids:
        h = _holes(solid)
        holes.update(f["row"] for f in h["found"])
        not_recognised += h["not_recognised"]
        uncertain += h["uncertain"]
        stepped += h["stepped"]

    warnings = unit_warnings(units)
    if not_recognised:
        warnings.append(f"cylinders_not_recognised:{not_recognised}")
    if uncertain:
        warnings.append(f"holes_uncertain:{uncertain}")
    if stepped:
        warnings.append(f"holes_stepped:{stepped}")
    return {
        "ok": True,
        "outputs": {
            "size_mm": [round(v, 3) for v in size],
            "volume_cm3": round(volume_mm3 / 1000, 4),
            "surface_cm2": round(surface_mm2 / 100, 4),
            "holes": _rows(holes),
            "body_count": len(solids),
        },
        "warnings": warnings,
    }


def _face_triangles(face: Any, positions: list[float], index: list[int]) -> None:
    """Adds the triangles of one meshed face, in millimetres, facing outwards."""
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location

    location = TopLoc_Location()
    mesh = BRep_Tool.Triangulation_s(face, location)
    if mesh is None:
        return
    moved = location.Transformation()
    first = len(positions) // 3
    for i in range(1, mesh.NbNodes() + 1):
        p = mesh.Node(i).Transformed(moved)
        positions.extend((round(p.X(), 3), round(p.Y(), 3), round(p.Z(), 3)))
    reversed_ = face.Orientation() == TopAbs_REVERSED
    for i in range(1, mesh.NbTriangles() + 1):
        a, b, c = mesh.Triangle(i).Get()
        if reversed_:
            b, c = c, b
        index.extend((first + a - 1, first + b - 1, first + c - 1))


def part_view(path: str, max_triangles: int) -> dict[str, Any]:
    """Triangles for the picture of the part on the review screen (decision 0025), with the
    triangles of each recognised hole row listed as ranges, so the screen can mark them."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    read = _read(path)
    if isinstance(read, dict):
        return read
    shape, _, solids = read
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box, False)
    lo, hi = box.CornerMin(), box.CornerMax()
    largest = max(hi.X() - lo.X(), hi.Y() - lo.Y(), hi.Z() - lo.Z(), 1.0)
    # Fine enough to see holes, coarse enough for a browser: 0.1 % of the part's size.
    BRepMesh_IncrementalMesh(shape, largest * 0.001, False, 0.35, False)

    positions: list[float] = []
    index: list[int] = []
    rows: dict[tuple[float, float, bool], dict[str, Any]] = {}
    for solid in solids:
        hole_faces: list[tuple[Any, tuple[float, float, bool]]] = []
        for h in _holes(solid)["found"]:
            row = rows.setdefault(h["row"], {"count": 0, "ranges": []})
            row["count"] += 1
            hole_faces.extend((f, h["row"]) for f in h["faces"])
        faces = TopExp_Explorer(solid, TopAbs_FACE)
        while faces.More():
            face = TopoDS.Face(faces.Current())
            faces.Next()
            start = len(index)
            _face_triangles(face, positions, index)
            if len(index) // 3 > max_triangles:
                return {"ok": False, "error": "part_too_detailed"}
            row_key = next((r for f, r in hole_faces if f.IsSame(face)), None)
            if row_key is not None and len(index) > start:
                rows[row_key]["ranges"].append([start, len(index) - start])
    if not index:
        return {"ok": False, "error": "cad_unreadable"}
    return {
        "ok": True,
        "positions": positions,
        "index": index,
        "holes": [
            {"diameter_mm": d, "depth_mm": depth, "through": through} | rows[(d, depth, through)]
            for (d, depth, through) in sorted(rows)
        ],
    }


def main() -> None:
    source, target = sys.argv[1], sys.argv[2]
    try:
        # "view <max triangles>": the picture for the review screen
        result = part_view(source, int(sys.argv[4])) if len(sys.argv) > 3 else measure(source)
    except (
        MemoryError,
        ImportError,
    ):  # out of memory, or Open CASCADE could not load: not the file
        result = {"ok": False, "error": "cad_failed"}
    except Exception:  # noqa: BLE001 - any other failure inside Open CASCADE: "could not read"
        result = {"ok": False, "error": "cad_unreadable"}
    with open(target, "w", encoding="utf-8") as f:
        json.dump(result, f)


if __name__ == "__main__":
    main()
