"""The millimetre master geometry shared by the view cube and printed part.

``size`` always measures the distance between opposite *planar cube faces*.
The diagonal corner flats are circular sections of genuine spherical corners,
not triangular chamfers.  Brass hardware is represented by an unthreaded insert
seat; thread pitch and heat-set compensation depend on the hardware and process.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import math

import manifold3d as manifold
import numpy as np
import trimesh


@dataclass(frozen=True)
class CubeSpec:
    """Dimensions in mm; only ``size`` is needed for an ordinary cube.

    ``clearance`` is a signed *radial* allowance, so insert bores have diameter
    ``insert_diameter + 2 * clearance``.  Negative values reduce the pilot hole
    for an interference fit.  The default references an M6 heat-set insert
    with 8 mm outside diameter and 6 mm length; confirm the pilot allowance
    against the insert manufacturer's guidance and the printing process.
    Four diagonal pairs are numbered by
    their +X receiver corners: 0=+++, 1=++-, 2=+-+, 3=+--.  A selected pair
    retains that insert seat and opens the opposite corner for socket access.
    The larger access bore ends at the back of the retained insert seat.
    Consequently a selected pair has one receiver and one access opening;
    unselected pairs have two blind insert seats.

    ``corner_cuts=False`` leaves the spherical corners intact and omits all
    insert seats.  Seat dimensions remain stored for later re-enabling.
    ``insert_depth`` is the hole depth, not the spherical trimming thickness.
    ``through_pairs=True`` selects all four pairs; ``False`` selects none.
    ``segments`` controls approximation of round surfaces, not dimensions.
    """

    size: float = 40.0
    flat_diameter: float = 10.0
    insert_diameter: float = 8.0
    insert_depth: float = 6.0
    clearance: float = -0.2
    through_pairs: tuple[int, ...] | bool = ()
    socket_diameter: float = 9.0
    segments: int = 96
    corner_cuts: bool = True
    fillet_radius: float | None = None

    def __post_init__(self) -> None:
        if self.fillet_radius is not None:
            if isinstance(self.fillet_radius, bool) or not isinstance(self.fillet_radius, (int, float)) or not math.isfinite(self.fillet_radius) or self.fillet_radius <= 0:
                raise ValueError("fillet_radius must be a finite positive number in mm")
            object.__setattr__(self, "fillet_radius", float(self.fillet_radius))
        if not isinstance(self.corner_cuts, bool):
            raise ValueError("corner_cuts must be True or False")
        for name in ("size", "flat_diameter", "insert_diameter", "insert_depth", "socket_diameter"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite positive number in mm")
            object.__setattr__(self, name, float(value))
        if isinstance(self.clearance, bool) or not isinstance(self.clearance, (int, float)) or not math.isfinite(self.clearance):
            raise ValueError("clearance must be a finite signed radial allowance in mm")
        object.__setattr__(self, "clearance", float(self.clearance))
        if self.insert_bore_diameter <= 0:
            raise ValueError("insert_diameter + 2 * clearance must give a positive insert bore diameter")
        pairs = self.through_pairs
        if pairs is True:
            pairs = (0, 1, 2, 3)
        elif pairs is False:
            pairs = ()
        else:
            try:
                pairs = tuple(pairs)
            except TypeError as error:
                raise ValueError("through_pairs must be a sequence of pair indices 0..3, or bool") from error
            if any(isinstance(i, bool) or not isinstance(i, int) or i not in range(4) for i in pairs):
                raise ValueError("through_pairs indices must be integers 0..3")
            pairs = tuple(sorted(set(pairs)))
        object.__setattr__(self, "through_pairs", pairs)
        if isinstance(self.segments, bool) or not isinstance(self.segments, int) or self.segments < 32 or self.segments > 512:
            raise ValueError("segments must be an integer between 32 and 512")
        if self.edge_radius >= self.size / 2:
            raise ValueError("edge radius must be smaller than half the cube size")
        if not self.corner_cuts:
            if pairs:
                raise ValueError("through_pairs require corner_cuts=True")
            return
        if self.edge_radius < self.flat_diameter * .9:
            raise ValueError("circular corner flats require an edge radius of at least 0.9 * flat_diameter")
        # Preserve a visible annular face; this is not a strength qualification.
        if self.insert_bore_diameter > self.flat_diameter - 0.6:
            raise ValueError("insert bore needs at least 0.3 mm of radial material inside the circular flat")
        if pairs and self.socket_diameter > self.flat_diameter - 0.6:
            raise ValueError("socket opening needs at least 0.3 mm of radial material inside the circular flat")
        if pairs and self.socket_diameter < self.insert_bore_diameter:
            raise ValueError("socket_diameter must be at least the insert bore diameter for the stepped access bore")
        if self.insert_depth >= self.corner_offset - 0.6:
            raise ValueError("insert_depth leaves no central wall between opposite blind seats")

    @property
    def edge_radius(self) -> float:
        """Linked fillet radius; the 0.9 factor keeps flats within spherical patches."""
        if self.fillet_radius is not None:
            return self.fillet_radius
        if not self.corner_cuts:
            return self.size * 0.18
        return max(self.size * 0.18, self.flat_diameter * 0.9)

    @property
    def insert_bore_diameter(self) -> float:
        return self.insert_diameter + 2 * self.clearance

    @property
    def corner_offset(self) -> float:
        """Diagonal distance to a flat, or to the rounded tip when cuts are off."""
        radius = self.edge_radius
        core_half = self.size / 2 - radius
        if not self.corner_cuts:
            return math.sqrt(3) * core_half + radius
        return math.sqrt(3) * core_half + math.sqrt(radius * radius - (self.flat_diameter / 2) ** 2)


def corner_normals() -> np.ndarray:
    """Eight outward unit normals: +X receivers first, then their opposites."""
    positive = np.asarray(((1, 1, 1), (1, 1, -1), (1, -1, 1), (1, -1, -1)), dtype=float)
    return np.concatenate((positive, -positive)) / math.sqrt(3)


def corner_centers(spec: CubeSpec) -> np.ndarray:
    """Eight flat centres, or rounded corner tips when cuts are disabled, in mm."""
    return corner_normals() * spec.corner_offset


def _cylinder(start: np.ndarray, end: np.ndarray, radius: float, segments: int) -> manifold.Manifold:
    delta = end - start
    length = float(np.linalg.norm(delta))
    direction = delta / length
    reference = np.asarray((0.0, 0.0, 1.0)) if abs(direction[2]) < 0.9 else np.asarray((1.0, 0.0, 0.0))
    x = np.cross(reference, direction)
    x /= np.linalg.norm(x)
    y = np.cross(direction, x)
    transform = np.column_stack((x, y, direction, start))
    return manifold.Manifold.cylinder(length, radius, circular_segments=segments).transform(transform)


@lru_cache(maxsize=24)
def _master_mesh(spec: CubeSpec) -> trimesh.Trimesh:
    radius = spec.edge_radius
    core = spec.size - 2 * radius
    # Minkowski dilation gives cylindrical edges and spherical corners, retaining
    # planar faces exactly at +/-size/2 rather than increasing the nominal size.
    solid = manifold.Manifold.cube((core,) * 3, center=True).minkowski_sum(
        manifold.Manifold.sphere(radius, circular_segments=spec.segments)
    )
    if spec.corner_cuts:
        normals = corner_normals()
        rounded_vertices = np.asarray(solid.to_mesh64().vert_properties)[:, :3]
        support = (rounded_vertices @ normals.T).max(axis=0)
        margin = max(1e-7, spec.size * 1e-7)
        if np.any(support <= spec.corner_offset + margin):
            raise ValueError(
                f"segments={spec.segments} is too low to resolve {spec.flat_diameter:g} mm "
                f"corner flats at cube size {spec.size:g} mm; increase segments"
            )
        for normal in normals:
            # trim_by_plane keeps the positive half-space of its argument.
            solid = solid.trim_by_plane(-normal, -spec.corner_offset)
        epsilon = max(0.01, spec.size * 0.001)
        cutters: list[manifold.Manifold] = []
        for i, normal in enumerate(normals):
            if i >= 4 and i - 4 in spec.through_pairs:
                continue  # This seat is replaced by a socket entrance below.
            # Overlap the two CSG cutters in selected pairs.  Their union still
            # changes diameter precisely at the nominal receiver pocket bottom.
            overlap = epsilon if i < 4 and i in spec.through_pairs else 0
            start = normal * (spec.corner_offset - spec.insert_depth - overlap)
            end = normal * (spec.corner_offset + epsilon)
            cutters.append(_cylinder(start, end, spec.insert_bore_diameter / 2, spec.segments))
        for pair in spec.through_pairs:
            normal = normals[pair]
            start = -normal * (spec.corner_offset + epsilon)
            end = normal * (spec.corner_offset - spec.insert_depth)
            cutters.append(_cylinder(start, end, spec.socket_diameter / 2, spec.segments))
        solid = solid - manifold.Manifold.batch_boolean(cutters, manifold.OpType.Add)
    if solid.status() != manifold.Error.NoError or solid.is_empty():
        raise RuntimeError(f"Cube solid construction failed: {solid.status()}")
    if len(solid.decompose()) != 1:
        raise ValueError("These dimensions separate the printed cube into disconnected solids")
    raw = solid.to_mesh64()
    mesh = trimesh.Trimesh(vertices=np.asarray(raw.vert_properties)[:, :3], faces=np.asarray(raw.tri_verts), process=True)
    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume <= 0:
        raise RuntimeError("Cube construction did not produce a closed, outward-facing solid")
    mesh.metadata.update({
        "units": "mm",
        "size": spec.size,
        "flat_diameter": spec.flat_diameter,
        "edge_radius": spec.edge_radius,
        "insert_bore_diameter": spec.insert_bore_diameter,
        "through_pairs": list(spec.through_pairs),
        "corner_cuts": spec.corner_cuts,
    })
    return mesh


def build_mesh(spec: CubeSpec | None = None) -> trimesh.Trimesh:
    """Return an independent, centred printable surface mesh in millimetres.

    This mesh includes the actual insert pockets and access bores.  The viewer
    uses this same surface; it does not substitute a cosmetic rounded cube.
    MuJoCo's convex mesh collision approximation must not be used to infer hole
    collision geometry.  For a static visual use ``contype=0 conaffinity=0``.
    """
    if spec is None:
        spec = CubeSpec()
    if not isinstance(spec, CubeSpec):
        raise TypeError("spec must be a CubeSpec")
    return _master_mesh(spec).copy()


def export_stl(path: str | Path, spec: CubeSpec | None = None) -> Path:
    """Export a single connected watertight STL in mm with its base at Z=0."""
    destination = Path(path).expanduser()
    if destination.suffix.lower() != ".stl":
        raise ValueError("STL export path must end in .stl")
    mesh = build_mesh(spec)
    mesh.apply_translation((0, 0, -mesh.bounds[0, 2]))
    destination.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(destination, file_type="stl")
    return destination
