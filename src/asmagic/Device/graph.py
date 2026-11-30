"""A graph of explicit frame relations. Missing calibration is never identity."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
from typing import Any, Iterable

from .geometry import OpticalRay, Transform, Vector3
from .profile import DeviceProfile


class UnknownTransformError(ValueError):
    """No fully known path joins the requested coordinate frames."""


@dataclass(frozen=True)
class _Link:
    target: str
    source: str
    transform: Transform | None
    status: str


class FrameGraph:
    """Named right-handed coordinate frames with invertible, explicit edges.

    Independent devices' local ``device:00`` frames are deliberately distinct.
    Register ``world:00`` and measured relations when sharing a world frame.
    Cycle closure is checked when adding known edges to avoid path-dependent
    results. Unknown edges may be recorded with ``transform=None``.
    """

    def __init__(self) -> None:
        self._frames: set[str] = set()
        self._links: dict[tuple[str, str], _Link] = {}

    @property
    def frames(self) -> tuple[str, ...]:
        return tuple(sorted(self._frames))

    def register_frame(self, name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("frame name must be a nonempty string")
        self._frames.add(name)

    def set_transform(
        self, target: str, source: str, transform: Transform | None, *, status: str
    ) -> None:
        """Store ``T_target_from_source`` and automatically support its inverse.

        ``status`` is required: ``defined``, ``measured``, ``nominal`` or
        ``illustrative`` for a known transform; ``unknown`` for ``None``.
        """
        if transform is None:
            if status != "unknown":
                raise ValueError("a null transform must have status='unknown'")
        elif not isinstance(transform, Transform):
            raise TypeError("transform must be a Transform or None")
        elif status not in {"defined", "measured", "nominal", "illustrative"}:
            raise ValueError("known transforms require defined/measured/nominal/illustrative status")
        self.register_frame(target)
        self.register_frame(source)
        if target == source:
            if transform is None or not transform.is_close(Transform.identity()):
                raise ValueError("a frame's transform to itself is exactly identity")
            return
        excluded = {(target, source), (source, target)}
        if transform is not None:
            alternate = self._find_path(target, source, exclude=excluded)
            if alternate is not None and not alternate.is_close(transform):
                raise ValueError("transform conflicts with an existing path (inconsistent cycle)")
        self._links.pop((source, target), None)
        self._links[(target, source)] = _Link(target, source, transform, status)

    def _find_path(
        self, target: str, source: str, *, exclude: set[tuple[str, str]] | None = None
    ) -> Transform | None:
        if source == target:
            return Transform.identity()
        adjacency: dict[str, list[tuple[str, Transform]]] = {name: [] for name in self._frames}
        for key, link in self._links.items():
            if link.transform is None or (exclude is not None and key in exclude):
                continue
            adjacency[link.source].append((link.target, link.transform))
            adjacency[link.target].append((link.source, link.transform.inverse()))
        queue = deque([(source, Transform.identity())])
        visited = {source}
        while queue:
            current, current_from_source = queue.popleft()
            for next_frame, next_from_current in adjacency[current]:
                if next_frame in visited:
                    continue
                next_from_source = next_from_current @ current_from_source
                if next_frame == target:
                    return next_from_source
                visited.add(next_frame)
                queue.append((next_frame, next_from_source))
        return None

    def transform(self, target: str, source: str) -> Transform:
        for name in (target, source):
            if name not in self._frames:
                raise UnknownTransformError(f"frame {name!r} is not registered")
        result = self._find_path(target, source)
        if result is None:
            raise UnknownTransformError(
                f"no known transform from {source!r} to {target!r}; measurement/calibration is required"
            )
        return result

    def transform_point(self, target: str, source: str, point: Iterable[float]) -> Vector3:
        return self.transform(target, source).apply_point(point)

    def transform_ray(self, target: str, source: str, ray: OpticalRay) -> OpticalRay:
        return ray.transformed(self.transform(target, source))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "0.1", "unit": "m", "vector_convention": "column",
            "matrix_layout": "rows", "transform_convention": "target_from_source",
            "frames": list(self.frames),
            "transforms": [
                {
                    "target": link.target, "source": link.source, "status": link.status,
                    "matrix": None if link.transform is None else link.transform.to_list(),
                }
                for _, link in sorted(self._links.items())
            ],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=indent)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FrameGraph:
        conventions = {
            "schema_version": "0.1", "unit": "m", "vector_convention": "column",
            "matrix_layout": "rows", "transform_convention": "target_from_source",
        }
        for key, value in conventions.items():
            if data.get(key) != value:
                raise ValueError(f"{key} must be {value!r}")
        if not isinstance(data.get("frames"), list) or not isinstance(data.get("transforms"), list):
            raise ValueError("frames and transforms must be arrays")
        graph = cls()
        for name in data["frames"]:
            graph.register_frame(name)
        for link in data["transforms"]:
            if not isinstance(link, dict) or any(key not in link for key in ("target", "source", "status", "matrix")):
                raise ValueError("each transform needs target, source, status and matrix")
            if link["target"] not in graph._frames or link["source"] not in graph._frames:
                raise ValueError("transform endpoints must appear in frames")
            transform = None if link["matrix"] is None else Transform(link["matrix"])
            graph.set_transform(link["target"], link["source"], transform, status=link["status"])
        return graph

    @classmethod
    def from_json(cls, text: str) -> FrameGraph:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("frame graph JSON must contain an object")
        return cls.from_dict(data)


def device_graph(profile: DeviceProfile, *, graph: FrameGraph | None = None) -> FrameGraph:
    """Add one device's draft-v0.1 frames to a new or existing graph.

    ``00_device = 01_device`` is only a *local* default. Camera mechanical and
    optical relations are explicitly unknown. 03 faces the rear, with X and Z
    reversed relative to 01 and Y unchanged;
    04 is the proposed body-bounding-box top-left reference, not a pixel origin.
    Adding an already-present device is rejected to protect custom 00 settings.
    """
    graph = graph if graph is not None else FrameGraph()
    if any(profile.frame(code) in graph.frames for code in ("00", "01", "02", "03", "04")):
        raise ValueError(f"device {profile.device_id!r} is already present")
    screen = profile.frame("01")
    graph.set_transform(screen, profile.frame("00"), Transform.identity(), status="defined")
    graph.set_transform(screen, profile.frame("02"), Transform.from_rotation_translation(
        ((1, 0, 0), (0, -1, 0), (0, 0, -1))
    ), status="defined")
    dimension_status = profile.measurement_status
    graph.set_transform(screen, profile.frame("03"), Transform.from_rotation_translation(
        ((-1, 0, 0), (0, 1, 0), (0, 0, -1)), (0, 0, -profile.screen_to_back_m)
    ), status=dimension_status)
    graph.set_transform(screen, profile.frame("04"), Transform.from_translation(
        -profile.display_width_m / 2, profile.display_height_m / 2, 0
    ), status=dimension_status)
    for sensor in ("11", "12", "13", "14"):
        graph.set_transform(screen, profile.frame(sensor), None, status="unknown")
        for primes in ("'", "''", "'''"):
            graph.set_transform(profile.frame(sensor), profile.frame(sensor + primes), None, status="unknown")
    return graph
