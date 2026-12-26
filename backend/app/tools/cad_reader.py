"""Reads a STEP file and measures it (section 9.2). Runs as its own process:

    python -I cad_reader.py <step file> <result file>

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


def measure(path: str) -> dict[str, Any]:  # noqa: PLR0915 - one pass over one file
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepTools import BRepTools
    from OCP.collections import Sequence_TCollection_AsciiString
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Solid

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

    solids: list[TopoDS_Solid] = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        solids.append(TopoDS.Solid(explorer.Current()))
        explorer.Next()
    if not solids:
        return {"ok": False, "error": "cad_no_solid"}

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
    not_recognised = 0
    uncertain = 0
    stepped = 0
    for solid in solids:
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
            g = groups.setdefault(key, {"turn": 0.0, "lo": math.inf, "hi": -math.inf})
            g["turn"] += u1 - u0
            g["lo"], g["hi"] = min(g["lo"], *ends), max(g["hi"], *ends)
            g["line"] = (dx, dy, dz, px, py, pz, radius)

        classifier = BRepClass3d_SolidClassifier(solid)
        found: list[tuple[tuple[float, ...], float, float]] = []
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
            depth = round(g["hi"] - g["lo"], 2)
            holes[(round(2 * radius, 2), depth, open_lo and open_hi)] += 1
            found.append((line, g["lo"], g["hi"]))

        # Holes on the same axis that touch are one stepped hole (a counterbore or a seat).
        for i, (line, lo, hi) in enumerate(found):
            if any(
                j != i
                and all(abs(a - b) < 1e-3 for a, b in zip(line, other, strict=True))
                and (abs(lo - other_hi) < 0.01 or abs(hi - other_lo) < 0.01)
                for j, (other, other_lo, other_hi) in enumerate(found)
            ):
                stepped += 1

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
            "holes": [
                {"diameter_mm": d, "depth_mm": depth, "count": n, "through": through}
                for (d, depth, through), n in sorted(holes.items())
            ],
            "body_count": len(solids),
        },
        "warnings": warnings,
    }


def main() -> None:
    source, target = sys.argv[1], sys.argv[2]
    try:
        result = measure(source)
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
