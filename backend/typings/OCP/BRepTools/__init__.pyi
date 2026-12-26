from OCP.TopoDS import TopoDS_Face

class BRepTools:
    @staticmethod
    def UVBounds_s(face: TopoDS_Face) -> tuple[float, float, float, float]: ...
