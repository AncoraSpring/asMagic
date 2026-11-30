"""One geometry source for MuJoCo preview and millimeter STL export."""

from __future__ import annotations

from pathlib import Path

import mujoco

from .geometry import CubeSpec, build_mesh, export_stl
from .markers import MarkerLayout, append_markers


class AsCube:
    """A parametric cube; ``size`` is opposite planar face distance in mm.

    ``spec`` can supply a complete immutable specification instead. Rendering
    and printing share the actual Boolean mesh, including cavities. MuJoCo
    geometry is visual only: convex mesh collision cannot model these holes.
    """

    def __init__(self, size: float = 40, *, spec: CubeSpec | None = None,
                 marker_layout=None, show_markers: bool = False, **parameters):
        if spec is not None and (size != 40 or parameters):
            raise ValueError("pass either spec or size/geometry parameters")
        if spec is not None and not isinstance(spec, CubeSpec):
            raise TypeError("spec must be a CubeSpec")
        self._spec = spec if spec is not None else CubeSpec(size=size, **parameters)
        self.marker_layout = None if marker_layout is None else MarkerLayout.load(marker_layout)
        if self.marker_layout is not None:
            self.marker_layout.validate(self.spec)
        self.show_markers = show_markers

    @classmethod
    def from_marker_design(cls, design="blade34", *, show_markers=True, **parameters):
        """Create the supplied marker-cube preset, with dimensions in millimeters."""
        layout = MarkerLayout.load(design)
        return cls(spec=layout.cube_spec(**parameters), marker_layout=layout, show_markers=show_markers)

    @property
    def show_markers(self):
        return self._show_markers

    @show_markers.setter
    def show_markers(self, value):
        if not isinstance(value, bool):
            raise TypeError("show_markers must be True or False")
        if value and self.marker_layout is None:
            raise ValueError("select a marker layout to show its markers")
        self._show_markers = value

    def export_marker_layout(self, path):
        """Export marker-to-cube transforms and black-boundary corner coordinates in mm."""
        if self.marker_layout is None:
            raise ValueError("select a marker layout before exporting its coordinates")
        return self.marker_layout.export(path, self.spec)

    def export_marker_svg(self, path="asCube-markers.svg"):
        """Export printable vector labels at the current linked physical dimensions."""
        if self.marker_layout is None:
            raise ValueError("select a marker layout before exporting its print sheet")
        return self.marker_layout.export_print_svg(path, self.spec)

    @property
    def spec(self) -> CubeSpec:
        return self._spec

    @property
    def mesh(self):
        """Independent mesh in mm; edits cannot alter the master print geometry."""
        return build_mesh(self.spec)

    def export_stl(self, path: str | Path = "asCube.stl") -> Path:
        """Export a watertight millimeter mesh, with its base placed at Z=0."""
        return export_stl(path, self.spec)

    def to_mjcf(self) -> str:
        """Return a standalone XML scene for official MuJoCo Live or native MuJoCo."""
        from .mjcf import to_mjcf
        return to_mjcf(self.spec, marker_layout=self.marker_layout, show_markers=self.show_markers)

    def export_mjcf(self, path: str | Path = "asCube.xml") -> Path:
        """Export the cube as a standalone scene, with all mesh data inline."""
        from .mjcf import export_mjcf
        return export_mjcf(path, self.spec, marker_layout=self.marker_layout, show_markers=self.show_markers)

    def mujoco_xml(self, *, floor: bool = False) -> tuple[str, dict[str, bytes]]:
        """Return a full MJCF document and in-memory mesh assets.

        Mesh source coordinates are mm, with MJCF ``scale=.001`` for meters.
        The cube stays centered; STL print placement does not alter its pose.
        """
        plane = ('<geom name="floor" type="plane" size=".3 .3 .001" '
                 f'pos="0 0 {-self.spec.size / 2000 - .0002}" '
                 'rgba=".20 .23 .28 1"/>') if floor else ""
        xml = f'''<mujoco model="asCube">
          <compiler angle="radian"/>
          <visual>
            <global offwidth="1920" offheight="1200" glow="0"/>
            <quality offsamples="4" shadowsize="2048"/>
            <headlight ambient=".25 .25 .25" diffuse=".3 .3 .3" specular="0 0 0"/>
            <rgba haze=".12 .14 .18 1"/>
          </visual>
          <custom>
            <numeric name="filament.bloom.enabled" data="0"/>
            <numeric name="filament.bloom.strength" data="0"/>
            <numeric name="filament.cg.exposure" data="-0.7"/>
          </custom>
          <asset>
            <mesh name="ascube" file="ascube.stl" scale=".001 .001 .001"/>
            <texture type="skybox" builtin="gradient" rgb1=".13 .16 .20"
                     rgb2=".07 .09 .12" width="512" height="512"/>
            <material name="ascube_matte" rgba=".58 .62 .67 1" specular="0"
                      shininess="0" reflectance="0" emission="0" roughness="1" metallic="0"/>
          </asset>
          <worldbody>
            <light pos=".1 -.15 .3" dir="-.2 .4 -1" ambient="0 0 0"
                   diffuse=".3 .3 .3" specular="0 0 0"/>
            {plane}
            <geom name="calibration_cube" type="mesh" mesh="ascube"
                  material="ascube_matte" contype="0" conaffinity="0"/>
          </worldbody>
        </mujoco>'''
        if self.marker_layout is not None:
            import xml.etree.ElementTree as ET
            root = ET.fromstring(xml)
            append_markers(root, self.spec, self.marker_layout, self.show_markers)
            xml = ET.tostring(root, encoding="unicode")
        return xml, {"ascube.stl": self.mesh.export(file_type="stl")}

    def mujoco_model(self, *, floor: bool = False) -> mujoco.MjModel:
        xml, assets = self.mujoco_xml(floor=floor)
        return mujoco.MjModel.from_xml_string(xml, assets=assets)
