from OCP.Bnd import Bnd_Box
from OCP.TopoDS import TopoDS_Shape

class BRepBndLib:
    @staticmethod
    def Add_s(shape: TopoDS_Shape, box: Bnd_Box, useTriangulation: bool) -> None: ...
