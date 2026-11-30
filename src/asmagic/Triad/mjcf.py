"""Portable MJCF coordinate frames for MuJoCo scenes.

``size`` is the sphere diameter in millimeters. MJCF geometry uses meters.
The frame uses visual sites and contact-disabled, zero-mass geometry.
"""

from __future__ import annotations

import math
from pathlib import Path

from .export import _inputs
from .proportions import (
    AXIS_LENGTH,
    HEAD_LENGTH,
    HEAD_RADIUS,
    ORIGIN_RADIUS,
    SHAFT_FRACTION,
    SHAFT_RADIUS,
)


_SEGMENTS = 64
# MuJoCo rejects cone meshes whose area is below its mesh compiler tolerance.
# A one-micrometer sphere diameter leaves sufficient margin for this cone.
_MIN_DIAMETER_MM = 0.001
_COLORS = {"x": "1 0 0 1", "y": "0 1 0 1", "z": "0 0 1 1"}
_QUATERNIONS = {
    "x": "0.7071067811865476 0 0.7071067811865476 0",
    "y": "0.7071067811865476 -0.7071067811865476 0 0",
    "z": "1 0 0 0",
}


def _number(value: float) -> str:
    return format(value, ".16g")


def _vector(values: tuple[float, float, float]) -> str:
    return " ".join(_number(value) for value in values)


def to_mjcf(*, size: float = 20.0, axes: str = "xyz") -> str:
    """Return a portable MJCF model with inline assets and lengths in meters.

    The sphere is centered at the model origin. X, Y and Z indicate its positive
    local directions. All physical dimensions derive from ``size``.
    The origin sphere is a visualization site. Axis geometry groups 0, 1 and 2
    control X, Y and Z independently, while all parts are visible with default
    MuJoCo options. Named sites provide optional axis/origin labels through the
    site-label display setting. The model can be loaded directly or attached to
    another model's body, frame or site.

    Diameters below 0.001 mm are rejected because of MuJoCo's mesh-area tolerance.
    """
    diameter_mm, selected = _inputs(size, axes)
    if diameter_mm < _MIN_DIAMETER_MM:
        raise ValueError("MJCF sphere diameter must be at least 0.001 mm")
    diameter = diameter_mm / 1000.0
    shaft_length = AXIS_LENGTH * SHAFT_FRACTION * diameter
    origin_radius = ORIGIN_RADIUS * diameter
    vertices = [(0.0, 0.0, 0.0), (0.0, 0.0, HEAD_LENGTH)]
    faces: list[tuple[int, int, int]] = []
    for index in range(_SEGMENTS):
        angle = 2 * math.pi * index / _SEGMENTS
        vertices.append((HEAD_RADIUS * math.cos(angle), HEAD_RADIUS * math.sin(angle), 0.0))
        current = 2 + index
        following = 2 + (index + 1) % _SEGMENTS
        faces.extend(((0, following, current), (1, current, following)))

    scene = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f"<!-- asTriad: sphere diameter {_number(diameter_mm)} mm; MJCF lengths use meters. -->",
        '<mujoco model="asTriad">',
        '  <asset>',
        '    <material name="asTriad_matte" rgba="1 1 1 1" emission="0" specular="0.1" shininess="0.2" reflectance="0"/>',
    ]
    if selected:
        vertex_text = " ".join(_vector(vertex) for vertex in vertices)
        face_text = " ".join(" ".join(str(index) for index in face) for face in faces)
        scale = _vector((diameter, diameter, diameter))
        scene.extend((
            f'    <mesh name="asTriad_cone" inertia="shell" scale="{scale}" vertex="{vertex_text}" face="{face_text}"/>',
        ))
    scene.extend((
        '  </asset>',
        '  <worldbody>',
        '    <body name="asTriad">',
        f'      <site name="origin" type="sphere" group="0" size="{_number(origin_radius)}" material="asTriad_matte" rgba="0.8 0.83 0.88 1"/>',
    ))
    for axis in selected:
        group = "xyz".index(axis)
        direction = tuple(float(axis == candidate) for candidate in "xyz")
        endpoint = tuple(value * shaft_length for value in direction)
        label_position = tuple(value * AXIS_LENGTH * diameter for value in direction)
        scene.extend((
            f'      <geom name="{axis}_shaft" group="{group}" type="cylinder" fromto="0 0 0 {_vector(endpoint)}" size="{_number(SHAFT_RADIUS * diameter)}" material="asTriad_matte" rgba="{_COLORS[axis]}" mass="0" contype="0" conaffinity="0"/>',
            f'      <geom name="{axis}_head" group="{group}" type="mesh" mesh="asTriad_cone" pos="{_vector(endpoint)}" quat="{_QUATERNIONS[axis]}" material="asTriad_matte" rgba="{_COLORS[axis]}" mass="0" contype="0" conaffinity="0"/>',
            f'      <site name="{axis.upper()}" group="{group}" pos="{_vector(label_position)}" size="{_number(0.001 * diameter)}" rgba="{_COLORS[axis]}"/>',
        ))
    scene.extend(('    </body>', '  </worldbody>', '</mujoco>', ''))
    return "\n".join(scene)


def export_mjcf(path: str | Path, *, size: float = 20.0, axes: str = "xyz") -> Path:
    """Write a portable ``.xml`` model and return its path.

    Open the file in MuJoCo Live or native MuJoCo, or attach it to an existing
    model with MJCF ``attach`` or ``MjSpec.attach``.
    """
    target = Path(path)
    if target.suffix.lower() != ".xml":
        raise ValueError("MJCF output path must end in .xml")
    content = to_mjcf(size=size, axes=axes)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target
