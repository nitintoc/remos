from OCP.TopoDS import TopoDS_Shape

class BRepMesh_IncrementalMesh:
    def __init__(
        self,
        shape: TopoDS_Shape,
        linear_deflection: float,
        is_relative: bool,
        angular_deflection: float,
        in_parallel: bool,
    ) -> None: ...
