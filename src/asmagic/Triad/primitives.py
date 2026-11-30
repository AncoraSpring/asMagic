"""Asset-free cone facets built from MuJoCo's right-triangle primitive.

MuJoCo's built-in arrow couples cone width to shaft width. Representing the
cone with proper right triangles lets each keep its intended proportions,
without adding assets to the user's model or changing renderer internals.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from .proportions import AXIS_LENGTH, HEAD_RADIUS, SHAFT_FRACTION


CONE_SEGMENTS = 24
CONE_GEOM_COUNT = 4 * CONE_SEGMENTS
ARROW_GEOM_COUNT = 1 + CONE_GEOM_COUNT

# Proper rotations mapping an arrow's local +Z direction to local X, Y, or Z.
AXIS_ROTATIONS = np.array(
    [
        [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]],
        [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]],
        np.eye(3),
    ],
    dtype=np.float64,
)
AXIS_ROTATIONS.setflags(write=False)


@lru_cache(maxsize=1)
def cone_triangles() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return normalized positions, proper rotations, and triangle sizes.

    Every cone sector is split into two side and two base right triangles.
    Their canonical vertices are ``(0,0,0)``, ``(size[0],0,0)``, and
    ``(0,size[1],0)``, exactly as rendered by ``mjGEOM_TRIANGLE``. Normals
    point out of the closed cone. Lengths are multiples of sphere diameter D.
    """
    base = AXIS_LENGTH * SHAFT_FRACTION
    center = np.array([0.0, 0.0, base])
    tip = np.array([0.0, 0.0, AXIS_LENGTH])
    positions, rotations, sizes = [], [], []

    def add(origin: np.ndarray, a: np.ndarray, b: np.ndarray) -> None:
        first, second = a - origin, b - origin
        length_first, length_second = np.linalg.norm(first), np.linalg.norm(second)
        u, v = first / length_first, second / length_second
        normal = np.cross(u, v)
        normal /= np.linalg.norm(normal)
        positions.append(origin)
        rotations.append(np.column_stack((u, v, normal)))
        sizes.append((length_first, length_second, 0.0))

    for sector in range(CONE_SEGMENTS):
        angles = 2 * np.pi * np.array([sector, sector + 1]) / CONE_SEGMENTS
        a, b = np.column_stack(
            (
                HEAD_RADIUS * np.cos(angles),
                HEAD_RADIUS * np.sin(angles),
                np.full(2, base),
            )
        )
        midpoint = (a + b) / 2
        # Splitting along the sector bisector creates exact right triangles.
        add(midpoint, tip, a)
        add(midpoint, b, tip)
        add(midpoint, a, center)
        add(midpoint, center, b)

    result = (
        np.asarray(positions, dtype=np.float64),
        np.asarray(rotations, dtype=np.float64),
        np.asarray(sizes, dtype=np.float64),
    )
    for array in result:
        array.setflags(write=False)
    return result
