"""Export the physically sized triad as one printable, manifold STL solid.

STL coordinates are millimeters. The solid is moved upward by its actual lowest
surface so it rests on Z=0; X and Y still point horizontally and Z upward.
"""

from __future__ import annotations

import math
from pathlib import Path
import struct

import numpy as np

from .proportions import (
    AXIS_LENGTH,
    HEAD_RADIUS,
    ORIGIN_RADIUS,
    SHAFT_FRACTION,
    SHAFT_RADIUS,
)


_SEGMENTS = 64


def _inputs(size: float, axes: str) -> tuple[float, str]:
    if isinstance(size, (bool, np.bool_)):
        raise ValueError(
            "size must be a positive finite sphere diameter in millimeters"
        )
    try:
        diameter = float(size)
    except (ValueError, TypeError, OverflowError) as error:
        raise ValueError(
            "size must be a positive finite sphere diameter in millimeters"
        ) from error
    if not math.isfinite(diameter) or diameter <= 0:
        raise ValueError(
            "size must be a positive finite sphere diameter in millimeters"
        )
    # Binary STL uses float32 coordinates. Reject values that would overflow or
    # collapse its triangles instead of writing an apparently successful file.
    if (
        diameter
        > np.finfo(np.float32).max / (AXIS_LENGTH + max(ORIGIN_RADIUS, HEAD_RADIUS))
        or diameter * SHAFT_RADIUS < np.finfo(np.float32).tiny
    ):
        raise ValueError("size is outside the numeric range of binary STL coordinates")
    if not isinstance(axes, str) or any(axis not in "xyz" for axis in axes.lower()):
        raise ValueError(
            "axes must contain only x, y, z (or '' for the origin ball only)"
        )
    selected = "".join(axis for axis in "xyz" if axis in axes.lower())
    return diameter, selected


def build_mesh(size: float = 20.0, axes: str = "xyz") -> tuple[np.ndarray, np.ndarray]:
    """Return vertices in millimeters and outward triangle indices.

    All primitive lengths derive from the sphere diameter. Boolean union removes
    the intersecting internal walls, leaving a single connected closed surface.
    Mesh resolution is fixed, so ``size`` is the only geometric size parameter.
    Uses manifold3d from the standard installation for solid geometry operations.
    """
    diameter, selected = _inputs(size, axes)
    try:
        from manifold3d import Error, Manifold
    except ImportError as error:
        raise ImportError(
            "STL export requires manifold3d; reinstall asTriad to restore its dependencies"
        ) from error

    solid = Manifold.sphere(ORIGIN_RADIUS, circular_segments=_SEGMENTS)
    if selected:
        shaft_length = AXIS_LENGTH * SHAFT_FRACTION
        cone_length = AXIS_LENGTH - shaft_length
        shaft = Manifold.cylinder(
            shaft_length, SHAFT_RADIUS, circular_segments=_SEGMENTS
        )
        cone = Manifold.cylinder(
            cone_length,
            HEAD_RADIUS,
            0.0,
            circular_segments=_SEGMENTS,
        ).translate((0.0, 0.0, shaft_length))
        arrow = shaft + cone
        for axis in selected:
            oriented = (
                arrow.rotate((0.0, 90.0, 0.0))
                if axis == "x"
                else arrow.rotate((-90.0, 0.0, 0.0))
                if axis == "y"
                else arrow
            )
            solid = solid + oriented

    if (
        solid.status() != Error.NoError
        or solid.is_empty()
        or solid.volume() <= 0
        or len(solid.decompose()) != 1
    ):
        raise RuntimeError(
            "could not create a single connected printable asTriad solid"
        )
    # Keep union computations at unit scale, then scale its final vertices. This
    # avoids changing tessellation or Boolean tolerances when the user changes D.
    mesh = solid.to_mesh()
    vertices = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64).copy()
    vertices[:, 2] -= vertices[:, 2].min()
    vertices *= diameter
    faces = np.asarray(mesh.tri_verts, dtype=np.uint32).copy()
    return vertices, faces


def export_stl(path: str | Path, *, size: float = 20.0, axes: str = "xyz") -> Path:
    """Write a binary STL in millimeters and return its output path.

    The exported model is the solid union of the origin ball and selected axes.
    Its lowest point rests on Z=0. Import the STL into the slicer using
    millimeters and configure print orientation and supports there.
    """
    target = Path(path)
    if target.suffix.lower() != ".stl":
        raise ValueError("STL output path must end in .stl")
    vertices, faces = build_mesh(size=size, axes=axes)
    triangles = vertices[faces]
    normals = np.cross(
        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    )
    lengths = np.linalg.norm(normals, axis=1)
    if not np.all(np.isfinite(lengths)) or np.any(lengths <= 0):
        raise ValueError("size produces invalid STL triangle normals")
    normals /= lengths[:, None]
    records = np.zeros(
        len(faces),
        dtype=np.dtype(
            [
                ("normal", "<f4", (3,)),
                ("vertices", "<f4", (3, 3)),
                ("attribute", "<u2"),
            ]
        ),
    )
    records["normal"] = normals
    records["vertices"] = triangles
    header = b"asTriad printable solid | units: millimeters | build plate Z=0".ljust(
        80, b"\x00"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(header + struct.pack("<I", len(faces)) + records.tobytes())
    return target
