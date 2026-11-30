"""Right-handed rigid transforms, using column vectors and metres.

``target_from_source.apply_point(point)`` computes ``p_target = T_target_from_source p_source``.
Matrices are represented as four *rows* for JSON interchange. Reflections are
rejected: a mirrored preview is a 2D display operation, not a rigid rotation.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt
from numbers import Real
from typing import Iterable, Sequence

Vector3 = tuple[float, float, float]
Matrix4 = tuple[tuple[float, float, float, float], ...]


def finite_number(value: Real, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if not isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def vector3(values: Iterable[Real], name: str = "vector") -> Vector3:
    result = tuple(finite_number(x, name) for x in values)
    if len(result) != 3:
        raise ValueError(f"{name} must have exactly three components")
    return result  # type: ignore[return-value]


def unit_vector(values: Iterable[Real]) -> Vector3:
    result = vector3(values, "direction")
    length = sqrt(sum(x * x for x in result))
    if not isfinite(length) or length < 1e-15:
        raise ValueError("direction must have nonzero, finite length")
    return tuple(x / length for x in result)  # type: ignore[return-value]


@dataclass(frozen=True)
class Transform:
    """A proper rigid 4×4 transform; not a scale, shear or mirror.

    ``A_from_B @ B_from_C`` produces ``A_from_C``. Translation is metres.
    """

    matrix: Matrix4

    def __post_init__(self) -> None:
        rows = tuple(tuple(finite_number(v, "matrix entry") for v in row) for row in self.matrix)
        if len(rows) != 4 or any(len(row) != 4 for row in rows):
            raise ValueError("matrix must have four rows of four numbers")
        if any(abs(rows[3][i] - (1.0 if i == 3 else 0.0)) > 1e-9 for i in range(4)):
            raise ValueError("homogeneous bottom row must be [0, 0, 0, 1]")
        r = tuple(row[:3] for row in rows[:3])
        for i in range(3):
            for j in range(3):
                dot = sum(r[k][i] * r[k][j] for k in range(3))
                if abs(dot - (1.0 if i == j else 0.0)) > 1e-8:
                    raise ValueError("rotation must be orthonormal (no scale or shear)")
        determinant = (
            r[0][0] * (r[1][1] * r[2][2] - r[1][2] * r[2][1])
            - r[0][1] * (r[1][0] * r[2][2] - r[1][2] * r[2][0])
            + r[0][2] * (r[1][0] * r[2][1] - r[1][1] * r[2][0])
        )
        if abs(determinant - 1.0) > 1e-8:
            raise ValueError("rotation must have determinant +1; reflections are not rotations")
        object.__setattr__(self, "matrix", rows)

    @classmethod
    def identity(cls) -> Transform:
        return cls(((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)))

    @classmethod
    def from_translation(cls, x: Real, y: Real, z: Real) -> Transform:
        return cls(((1, 0, 0, x), (0, 1, 0, y), (0, 0, 1, z), (0, 0, 0, 1)))

    @classmethod
    def from_rotation_translation(
        cls, rotation: Sequence[Sequence[Real]], translation: Iterable[Real] = (0, 0, 0)
    ) -> Transform:
        rows = tuple(tuple(row) for row in rotation)
        if len(rows) != 3 or any(len(row) != 3 for row in rows):
            raise ValueError("rotation must have three rows of three numbers")
        t = vector3(translation, "translation")
        return cls(tuple(tuple(rows[i]) + (t[i],) for i in range(3)) + ((0, 0, 0, 1),))

    @classmethod
    def from_quaternion_translation(
        cls, quaternion_wxyz: Iterable[Real], translation: Iterable[Real] = (0, 0, 0)
    ) -> Transform:
        """Construct a pose from scalar-first quaternion (w,x,y,z) and metres.

        A nonzero finite quaternion is normalized. MuJoCo uses this order;
        adapters for libraries using (x,y,z,w) must explicitly reorder it.
        """
        values = tuple(finite_number(v, "quaternion component") for v in quaternion_wxyz)
        if len(values) != 4:
            raise ValueError("quaternion must have four components (w,x,y,z)")
        largest = max(abs(value) for value in values)
        if largest == 0:
            raise ValueError("quaternion must have nonzero length")
        scaled = tuple(value / largest for value in values)
        length = sqrt(sum(value * value for value in scaled))
        w, x, y, z = (value / length for value in scaled)
        return cls.from_rotation_translation((
            (1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)),
            (2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)),
            (2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)),
        ), translation)

    @property
    def translation(self) -> Vector3:
        return tuple(self.matrix[i][3] for i in range(3))  # type: ignore[return-value]

    @property
    def quaternion_wxyz(self) -> tuple[float, float, float, float]:
        """Return a normalized scalar-first quaternion for this rotation.

        This matches MuJoCo's quaternion order. Its sign is canonicalized to a
        nonnegative first nonzero component; q and -q represent the same pose.
        """
        r = self.matrix
        trace = r[0][0] + r[1][1] + r[2][2]
        if trace > 0:
            scale = sqrt(trace + 1) * 2
            q = (scale / 4, (r[2][1] - r[1][2]) / scale,
                 (r[0][2] - r[2][0]) / scale, (r[1][0] - r[0][1]) / scale)
        else:
            i = max(range(3), key=lambda k: r[k][k])
            j, k = (i + 1) % 3, (i + 2) % 3
            scale = sqrt(max(0, 1 + r[i][i] - r[j][j] - r[k][k])) * 2
            xyz = [0.0, 0.0, 0.0]
            xyz[i] = scale / 4
            xyz[j] = (r[j][i] + r[i][j]) / scale
            xyz[k] = (r[k][i] + r[i][k]) / scale
            q = ((r[k][j] - r[j][k]) / scale, *xyz)
        length = sqrt(sum(value * value for value in q))
        q = tuple(value / length for value in q)
        sign = next((1 if value > 0 else -1 for value in q if abs(value) > 1e-15), 1)
        return tuple(sign * value for value in q)

    def apply_direction(self, direction: Iterable[Real]) -> Vector3:
        v = vector3(direction, "direction")
        return tuple(sum(self.matrix[i][j] * v[j] for j in range(3)) for i in range(3))  # type: ignore[return-value]

    def apply_point(self, point: Iterable[Real]) -> Vector3:
        rotated = self.apply_direction(vector3(point, "point"))
        return tuple(rotated[i] + self.matrix[i][3] for i in range(3))  # type: ignore[return-value]

    def inverse(self) -> Transform:
        rotation = tuple(tuple(self.matrix[j][i] for j in range(3)) for i in range(3))
        translation = tuple(-sum(rotation[i][j] * self.matrix[j][3] for j in range(3)) for i in range(3))
        return Transform.from_rotation_translation(rotation, translation)

    def __matmul__(self, other: Transform) -> Transform:
        if not isinstance(other, Transform):
            return NotImplemented
        result = tuple(
            tuple(sum(self.matrix[i][k] * other.matrix[k][j] for k in range(4)) for j in range(4))
            for i in range(4)
        )
        return Transform(result)

    def is_close(self, other: Transform, tolerance: float = 1e-8) -> bool:
        return all(abs(self.matrix[i][j] - other.matrix[i][j]) <= tolerance for i in range(4) for j in range(4))

    def to_list(self) -> list[list[float]]:
        return [list(row) for row in self.matrix]


@dataclass(frozen=True)
class OpticalRay:
    """An unbounded half-line. ``point_at(distance_m)`` uses distance in metres.

    The direction is normalised; there is no far endpoint. A viewer's clipping
    distance does not change this geometric definition.
    """

    origin: Vector3 = (0.0, 0.0, 0.0)
    direction: Vector3 = (0.0, 0.0, 1.0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "origin", vector3(self.origin, "origin"))
        object.__setattr__(self, "direction", unit_vector(self.direction))

    def point_at(self, distance_m: Real) -> Vector3:
        distance = finite_number(distance_m, "distance_m")
        if distance < 0:
            raise ValueError("a ray only accepts distance_m >= 0")
        return tuple(self.origin[i] + distance * self.direction[i] for i in range(3))  # type: ignore[return-value]

    def transformed(self, transform: Transform) -> OpticalRay:
        return OpticalRay(transform.apply_point(self.origin), transform.apply_direction(self.direction))


def mirror_pixel_x(u: Real, width_px: int) -> float:
    """Mirror a pixel centre for display only: ``u' = width_px - 1 - u``."""
    if isinstance(width_px, bool) or not isinstance(width_px, int) or width_px <= 0:
        raise ValueError("width_px must be a positive integer")
    return width_px - 1 - finite_number(u, "u")


@dataclass(frozen=True)
class CameraIntrinsics:
    """Pinhole intrinsics for an unmirrored, undistorted output image.

    These are not generic raw ultrawide or LiDAR intrinsics. Crop, image rotation
    or resolution changes require matching intrinsics. Pixel centres are indexed
    from zero; corner rays pass through the four corner pixel centres.
    """

    fx: float
    fy: float
    cx: float
    cy: float
    width_px: int
    height_px: int

    def __post_init__(self) -> None:
        for name in ("fx", "fy", "cx", "cy"):
            object.__setattr__(self, name, finite_number(getattr(self, name), name))
        if self.fx <= 0 or self.fy <= 0:
            raise ValueError("focal lengths must be positive")
        for name in ("width_px", "height_px"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")

    def ray_for_pixel(self, u: Real, v: Real) -> OpticalRay:
        u = finite_number(u, "u")
        v = finite_number(v, "v")
        return OpticalRay(direction=((u - self.cx) / self.fx, (v - self.cy) / self.fy, 1.0))

    def corner_rays(self) -> tuple[OpticalRay, ...]:
        return tuple(self.ray_for_pixel(u, v) for u, v in (
            (0, 0), (self.width_px - 1, 0),
            (self.width_px - 1, self.height_px - 1), (0, self.height_px - 1),
        ))

    def frustum_points(self, depth_m: Real) -> tuple[Vector3, ...]:
        """Four corner intersections with a *visualisation* plane at +Z depth.

        The mathematical rays remain infinite. ``depth_m`` is optical Z depth,
        not Euclidean distance along each normalised ray.
        """
        depth = finite_number(depth_m, "depth_m")
        if depth <= 0:
            raise ValueError("depth_m must be positive")
        return tuple(ray.point_at(depth / ray.direction[2]) for ray in self.corner_rays())
