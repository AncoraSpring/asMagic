"""Standalone scenes for the official MuJoCo Live viewer and native MuJoCo.

The manufacturing mesh is embedded directly in the XML.  Loading the scene
requires no Python or external assets.
"""

from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

from .geometry import CubeSpec, build_mesh
from .markers import MarkerLayout, append_markers


def _numbers(values) -> str:
    return " ".join(format(float(value), ".16g") for value in values)


def to_mjcf(spec: CubeSpec | None = None, *, marker_layout=None, show_markers=True) -> str:
    """Return a self-contained MJCF scene, with lengths expressed in meters.

    Includes the same centred cube surface as STL export.  Geometry is static
    and visual only.  Native viewer controls can orbit the scene; XML does not
    reproduce the Python view-cube widget or install mouse callbacks.
    """
    layout = None if marker_layout is None else MarkerLayout.load(marker_layout)
    spec = (layout.cube_spec() if layout is not None else CubeSpec()) if spec is None else spec
    if not isinstance(show_markers, bool):
        raise TypeError("show_markers must be True or False")
    if not isinstance(spec, CubeSpec):
        raise TypeError("spec must be a CubeSpec")
    mesh = build_mesh(spec)

    root = ET.Element("mujoco", model="asCube")
    root.append(ET.Comment(
        f" asCube: opposite planar face distance {spec.size:g} mm; MJCF lengths use meters. "
    ))
    ET.SubElement(root, "compiler", angle="radian", inertiafromgeom="false")
    visual = ET.SubElement(root, "visual")
    ET.SubElement(visual, "global", azimuth="135", elevation="-25", offwidth="1920", offheight="1200",
                  glow="0")
    ET.SubElement(visual, "quality", offsamples="4", shadowsize="2048")
    ET.SubElement(visual, "headlight", ambient="0.25 0.25 0.25", diffuse="0.3 0.3 0.3",
                  specular="0 0 0")
    ET.SubElement(root, "statistic", center="0 0 0", extent=format(spec.size * .0015, ".16g"))
    defaults = ET.SubElement(root, "default")
    ET.SubElement(defaults, "geom", contype="0", conaffinity="0")
    rendering = ET.SubElement(root, "custom")
    for name, value in (("filament.bloom.enabled", "0"),
                        ("filament.bloom.strength", "0"),
                        ("filament.cg.exposure", "-0.7")):
        ET.SubElement(rendering, "numeric", name=name, data=value)

    assets = ET.SubElement(root, "asset")
    ET.SubElement(
        assets, "mesh", name="ascube_surface", inertia="shell",
        vertex=_numbers((mesh.vertices * .001).ravel()),
        face=" ".join(str(int(index)) for index in mesh.faces.ravel()),
    )
    ET.SubElement(
        assets, "texture", type="skybox", builtin="gradient",
        rgb1="0.13 0.16 0.20", rgb2="0.07 0.09 0.12", width="512", height="512",
    )
    ET.SubElement(assets, "material", name="ascube_matte", rgba="0.58 0.62 0.67 1",
                  specular="0", shininess="0", reflectance="0", emission="0",
                  roughness="1", metallic="0")
    world = ET.SubElement(root, "worldbody")
    ET.SubElement(world, "light", pos=_numbers((spec.size * .003, -spec.size * .004, spec.size * .005)),
                  dir="-0.2 0.4 -1", ambient="0 0 0", diffuse="0.3 0.3 0.3", specular="0 0 0")
    body = ET.SubElement(world, "body", name="asCube") if layout is not None else world
    ET.SubElement(
        body, "geom", name="calibration_cube", type="mesh", mesh="ascube_surface",
        material="ascube_matte", contype="0", conaffinity="0",
    )
    if layout is not None:
        append_markers(root, spec, layout, show_markers)
    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def export_mjcf(path: str | Path = "asCube.xml", spec: CubeSpec | None = None,
                *, marker_layout=None, show_markers=True) -> Path:
    """Write a standalone ``.xml`` scene for https://live.mujoco.org/."""
    target = Path(path).expanduser()
    if target.suffix.lower() != ".xml":
        raise ValueError("MJCF output path must end in .xml")
    content = to_mjcf(spec, marker_layout=marker_layout, show_markers=show_markers)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target
