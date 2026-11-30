"""Printable calibration cubes and a composable MuJoCo navigation widget."""

from .geometry import CubeSpec, build_mesh, export_stl
from .core import AsCube
from .markers import MarkerLayout, set_marker_visibility

__version__ = "0.4.0"
__all__ = ["launch", "Viewer", "AsCube", "CubeSpec", "ViewCube", "build_mesh", "export_stl",
           "to_mjcf", "export_mjcf", "MarkerLayout", "set_marker_visibility"]


def __getattr__(name):
    if name in ("launch", "Viewer"):
        from .api import launch, Viewer
        return {"launch": launch, "Viewer": Viewer}[name]
    if name == "ViewCube":
        from .widget import ViewCube
        return ViewCube
    if name in ("to_mjcf", "export_mjcf"):
        from .mjcf import to_mjcf, export_mjcf
        return {"to_mjcf": to_mjcf, "export_mjcf": export_mjcf}[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
