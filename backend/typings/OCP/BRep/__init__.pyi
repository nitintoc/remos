from OCP.Poly import Poly_Triangulation
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Face

class BRep_Tool:
    @staticmethod
    def Triangulation_s(
        face: TopoDS_Face, location: TopLoc_Location
    ) -> Poly_Triangulation | None: ...
