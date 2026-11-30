"""Device instances in a world anchored to a chosen device's frame 01."""

from __future__ import annotations

from dataclasses import dataclass

from .catalog import list_definitions, normalize_definition_name
from .frames import DeviceFrames
from .geometry import Transform, Vector3
from .graph import FrameGraph, UnknownTransformError


@dataclass(frozen=True)
class _DevicePose:
    frames: DeviceFrames
    tracking_from_01: Transform


class DeviceWorld:
    """A named device world with explicit, externally supplied poses.

    The caller supplies every pose in one tracking coordinate system, at the
    relevant sample time and displayed orientation. This class performs rigid
    coordinate calculations; it does not measure or track a device.

    ``world_fixed`` keeps the chosen device's initial 01 as the world origin.
    ``reference_following`` keeps the world attached to its current 01; updating
    that reference device changes the world coordinates of all other devices.
    """

    world_frame = "world:00"

    def __init__(
        self,
        reference_device_id: str,
        frames: DeviceFrames,
        *,
        tracking_from_01: Transform,
        mode: str = "world_fixed",
    ) -> None:
        if mode not in {"world_fixed", "reference_following"}:
            raise ValueError("mode must be world_fixed or reference_following")
        self._validate_device(reference_device_id, frames, tracking_from_01)
        self._reference_device_id = reference_device_id
        self._mode = mode
        self._tracking_from_world = tracking_from_01
        self._devices = {reference_device_id: _DevicePose(frames, tracking_from_01)}
        self._graph_snapshot: FrameGraph | None = None

    @classmethod
    def from_reference_01(
        cls,
        device_id: str,
        frames: DeviceFrames,
        *,
        tracking_from_01: Transform,
        mode: str = "world_fixed",
    ) -> DeviceWorld:
        """Place the world at this device's 01, with matching axes.

        Pass ``Transform.identity()`` explicitly if supplied poses already use
        the selected 01 as their coordinate system.
        """
        return cls(device_id, frames, tracking_from_01=tracking_from_01, mode=mode)

    @staticmethod
    def _validate_device(device_id: str, frames: DeviceFrames, pose: Transform) -> None:
        if not isinstance(device_id, str) or not device_id.strip() or ":" in device_id:
            raise ValueError("device_id must be a nonempty string without a colon")
        if not isinstance(frames, DeviceFrames):
            raise TypeError("frames must be DeviceFrames")
        if not isinstance(pose, Transform):
            raise TypeError("tracking_from_01 must be a Transform")

    @property
    def reference_device_id(self) -> str:
        return self._reference_device_id

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def tracking_from_world(self) -> Transform:
        """Current world frame expressed in the caller's tracking system."""
        return self._tracking_from_world

    @property
    def device_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._devices))

    def set_device(
        self,
        device_id: str,
        frames: DeviceFrames,
        *,
        tracking_from_01: Transform,
    ) -> None:
        """Add or update one externally supplied device pose snapshot.

        Update all moving devices from synchronized samples before querying a
        relation between them. No extrapolation or time alignment is inferred.
        """
        self._validate_device(device_id, frames, tracking_from_01)
        self._devices[device_id] = _DevicePose(frames, tracking_from_01)
        if device_id == self.reference_device_id and self.mode == "reference_following":
            self._tracking_from_world = tracking_from_01
        self._graph_snapshot = None

    def frame(self, device_id: str, name: str = "01") -> str:
        """Return a registered instance ID, e.g. phone-1:iPhone17Pro_11."""
        try:
            device = self._devices[device_id]
        except KeyError:
            raise UnknownTransformError(f"device {device_id!r} has no supplied pose") from None
        if not isinstance(name, str):
            raise ValueError("frame must be a two-digit code or full definition name")
        model_key = device.frames.model_key
        full_name = name if "_" in name else f"{model_key}_{name}"
        canonical = normalize_definition_name(full_name, revision=device.frames.definition_revision)
        if not canonical.startswith(model_key + "_"):
            raise ValueError(f"frame belongs to another model; expected {model_key!r}")
        return f"{device_id}:{canonical}"

    def _known_graph(self) -> FrameGraph:
        if self._graph_snapshot is not None:
            return self._graph_snapshot
        graph = FrameGraph()
        graph.register_frame(self.world_frame)
        world_from_tracking = self.tracking_from_world.inverse()
        for device_id, device in self._devices.items():
            screen = self.frame(device_id)
            graph.set_transform(self.world_frame, screen,
                                world_from_tracking @ device.tracking_from_01,
                                status="defined")
            names = list_definitions(device.frames.model_key,
                                     revision=device.frames.definition_revision)
            for name in names:
                source = self.frame(device_id, name)
                if source == screen:
                    continue
                try:
                    local = device.frames.resolve_frame(name).T_01_from_frame
                except UnknownTransformError:
                    graph.set_transform(screen, source, None, status="unknown")
                else:
                    graph.set_transform(screen, source, local, status="defined")
        self._graph_snapshot = graph
        return graph

    def to_graph(self) -> FrameGraph:
        """Return an independent graph snapshot, retaining unknown local frames."""
        return FrameGraph.from_dict(self._known_graph().to_dict())

    def transform(self, target: str, source: str) -> Transform:
        """Return target-from-source for full instance IDs or ``world_frame``."""
        canonical = []
        for name in (target, source):
            if name == self.world_frame:
                canonical.append(name)
                continue
            if not isinstance(name, str) or name.count(":") != 1:
                raise ValueError("use world_frame or a full device:definition instance ID")
            device_id, definition = name.split(":", 1)
            canonical.append(self.frame(device_id, definition))
            self._devices[device_id].frames.resolve_frame(definition)
        return self._known_graph().transform(*canonical)

    def world_from_frame(self, device_id: str, frame: str = "01") -> Transform:
        return self.transform(self.world_frame, self.frame(device_id, frame))

    def position(self, device_id: str, frame: str = "01") -> Vector3:
        """Return the requested frame's origin in world coordinates, in metres."""
        return self.world_from_frame(device_id, frame).translation
