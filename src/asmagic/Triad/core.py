"""Physically sized coordinate frames for MuJoCo.

``size`` sets the origin sphere's diameter in millimeters. All geometric lengths
are fixed multiples of that diameter, converted to MuJoCo meters. The frame's
position is the sphere center. Call :meth:`asTriad.append_to_scene` after each
scene update and :meth:`asTriad.draw_labels` after ``mjr_render`` for endpoint text.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from numbers import Integral
from typing import Literal, Sequence

import mujoco
import numpy as np

from ._label_image import label_image
from .primitives import ARROW_GEOM_COUNT, AXIS_ROTATIONS, cone_triangles
from .proportions import ORIGIN_RADIUS, SHAFT_FRACTION, AXIS_LENGTH, SHAFT_RADIUS


_AXES = "xyz"
_COLORS = ((1.0, 0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0))
_TEXT_COLORS = ((1.0, 0.35, 0.35), (0.35, 1.0, 0.45), (0.40, 0.65, 1.0))
_IDENTITY = np.eye(3, dtype=np.float64)

_LABEL_DISTANCE = 4.65


@dataclass(frozen=True)
class TriadLabel:
    """Text and its center or top-center anchor in model/world meters."""

    text: str
    position: tuple[float, float, float]
    color: tuple[float, float, float]
    subtitle: str | None = None
    anchor: Literal["center", "top"] = "center"


@dataclass(frozen=True)
class _Attachment:
    model: mujoco.MjModel
    kind: str
    object_id: int
    offset: np.ndarray
    rotation: np.ndarray


def _vector(value: Sequence[float], name: str) -> np.ndarray:
    try:
        result = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be three finite numbers") from exc
    if result.shape != (3,) or not np.all(np.isfinite(result)):
        raise ValueError(f"{name} must be three finite numbers")
    return result.copy()


def _rotation(value: Sequence[Sequence[float]] | None) -> np.ndarray:
    if value is None:
        return _IDENTITY.copy()
    try:
        result = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError("rotation must be a proper 3 by 3 rotation matrix") from exc
    if (
        result.shape != (3, 3)
        or not np.all(np.isfinite(result))
        or not np.allclose(result.T @ result, _IDENTITY, atol=1e-6, rtol=0)
        or not math.isclose(float(np.linalg.det(result)), 1.0, abs_tol=1e-6)
    ):
        raise ValueError("rotation must be a proper 3 by 3 rotation matrix")
    return result.copy()


def _camera(scene: mujoco.MjvScene) -> mujoco.MjvGLCamera:
    camera = mujoco.mjv_averageCamera(scene.camera[0], scene.camera[1])
    values = (
        *camera.pos,
        *camera.forward,
        *camera.up,
        camera.frustum_bottom,
        camera.frustum_top,
        camera.frustum_near,
        camera.frustum_far,
        camera.frustum_width,
        camera.frustum_center,
    )
    if (
        not np.all(np.isfinite(values))
        or camera.frustum_top <= camera.frustum_bottom
        or np.linalg.norm(camera.forward) < 1e-8
        or np.linalg.norm(np.cross(camera.forward, camera.up)) < 1e-8
        or (not camera.orthographic and camera.frustum_near <= 0)
    ):
        raise ValueError(
            "scene has no valid camera; call mjv_updateScene before drawing asTriad"
        )
    return camera


def _room_point(scene: mujoco.MjvScene, point: np.ndarray) -> np.ndarray:
    if not scene.enabletransform:
        return point
    room_pos = np.empty(3, dtype=np.float64)
    room_quat = np.empty(4, dtype=np.float64)
    mujoco.mjv_model2room(room_pos, room_quat, point, np.array([1.0, 0, 0, 0]), scene)
    return room_pos


def _basis(camera: mujoco.MjvGLCamera) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    forward = np.asarray(camera.forward, dtype=np.float64)
    forward = forward / np.linalg.norm(forward)
    right = np.cross(forward, camera.up)
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    return forward, right, up


class asTriad:
    """An origin sphere and independently selectable RGB axis arrows.

    ``size`` is the physical sphere diameter in millimeters. ``position`` locates
    the sphere center in world coordinates, in meters. ``rotation`` maps local
    XYZ axes into world coordinates; its columns are the axis directions.

    The frame has four logical parts: one sphere and three composite arrows.
    Native cylinders and triangle facets provide the rendering geometry. The
    caller owns the scene lifecycle, and appending preserves existing geoms.
    Use :attr:`geom_count` when reserving rendering-scene capacity.
    """

    def __init__(
        self,
        size: float = 12.0,
        axes: str = "xyz",
        labels: bool = True,
        name: str = "F",
        position: Sequence[float] = (0.0, 0.0, 0.0),
        rotation: Sequence[Sequence[float]] | None = None,
    ) -> None:
        if (
            not isinstance(name, str)
            or not name.isascii()
            or any(ord(char) < 32 or ord(char) > 126 for char in name)
        ):
            raise ValueError(
                "name must contain printable ASCII supported by MuJoCo's font"
            )
        self._name = name
        self._shows_frame_symbol = bool(name)
        self._caption: tuple[str, str | None] | None = None
        self.set_size(size)
        self.set_axes(axes)
        self.set_labels(labels)
        self.set_pose(position, rotation)

    @property
    def size(self) -> float:
        """Origin sphere diameter in millimeters."""
        return self._size

    @property
    def axes(self) -> str:
        """Selected axes in canonical XYZ order, expressed as lowercase text."""
        return self._axes

    @property
    def geom_count(self) -> int:
        """Required MuJoCo visual slots for the currently selected axes.

        Each arrow uses one native cylinder and 96 cone triangle facets.
        A full XYZ frame therefore needs 292 slots; an origin-only frame needs 1.
        """
        return 1 + len(self._axes) * ARROW_GEOM_COUNT

    @property
    def labels(self) -> bool:
        return self._labels

    @property
    def label(self) -> str | None:
        """The current custom frame label title, if set."""
        return self._caption[0] if self._caption else None

    def set_label(self, title: str | None, subtitle: str | None = None) -> None:
        """Show a title and optional subtitle below the origin, or clear with None.

        Replaces the default frame symbol. Axis letters still use set_labels().
        """
        if title is not None and not isinstance(title, str):
            raise TypeError("title must be a string or None")
        if subtitle is not None and not isinstance(subtitle, str):
            raise TypeError("subtitle must be a string or None")
        title = title.strip() if title is not None else ""
        self._caption = (title, (subtitle or "").strip() or None) if title else None
        self._shows_frame_symbol = False

    def label_anchor(self, camera_up: Sequence[float]) -> TriadLabel | None:
        """Return the custom caption for any renderer using a world-space camera up vector."""
        if self._caption is None:
            return None
        up = _vector(camera_up, "camera_up")
        length = float(np.linalg.norm(up))
        if not math.isfinite(length) or length == 0:
            raise ValueError("camera_up must have a finite nonzero length")
        point = self._position - (0.72 * self.world_diameter() / length) * up
        title, subtitle = self._caption
        return TriadLabel(title, tuple(point), (1.0, 1.0, 1.0), subtitle, "top")

    @property
    def name(self) -> str:
        return self._name

    @property
    def position(self) -> np.ndarray:
        """Return a copy of the sphere center's world position in meters."""
        return self._position.copy()

    @property
    def rotation(self) -> np.ndarray:
        return self._rotation.copy()

    @property
    def attachment(self) -> tuple[str, int] | None:
        """Bound ``(kind, object_id)`` or ``None`` for a fixed world pose."""
        if self._attachment is None:
            return None
        return self._attachment.kind, self._attachment.object_id

    def set_size(self, size: float) -> None:
        """Change the sole size input: sphere diameter in millimeters."""
        if isinstance(size, (bool, np.bool_)):
            raise ValueError("size must be a positive finite diameter in millimeters")
        try:
            value = float(size)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "size must be a positive finite diameter in millimeters"
            ) from exc
        if not math.isfinite(value) or value <= 0:
            raise ValueError("size must be a positive finite diameter in millimeters")
        self._size = value

    def set_axes(self, axes: str) -> None:
        """Show exactly the selected axes; ``''`` hides all three arrows."""
        if not isinstance(axes, str) or any(axis not in _AXES for axis in axes.lower()):
            raise ValueError(
                "axes must be a string containing only x, y, z (or '' to hide all)"
            )
        selected = axes.lower()
        self._axes = "".join(axis for axis in _AXES if axis in selected)

    def set_axis_visible(self, axis: str, visible: bool) -> None:
        """Toggle one axis while preserving the visibility of the others."""
        if not isinstance(axis, str) or len(axis) != 1 or axis.lower() not in _AXES:
            raise ValueError("axis must be x, y, or z")
        if not isinstance(visible, (bool, np.bool_)):
            raise ValueError("visible must be a boolean")
        selected = set(self._axes)
        if visible:
            selected.add(axis.lower())
        else:
            selected.discard(axis.lower())
        self._axes = "".join(item for item in _AXES if item in selected)

    def set_labels(self, visible: bool) -> None:
        if not isinstance(visible, (bool, np.bool_)):
            raise ValueError("labels must be a boolean")
        self._labels = bool(visible)

    def set_pose(
        self,
        position: Sequence[float],
        rotation: Sequence[Sequence[float]] | None = None,
    ) -> None:
        """Set the sphere center and orientation at a fixed world pose.

        ``position`` gives the sphere center in world coordinates, in meters.
        ``rotation=None`` selects identity. A successful update clears the
        attachment; validation errors preserve the current pose and attachment.
        """
        new_position = _vector(position, "position")
        new_rotation = _rotation(rotation)
        self.detach()
        self._position, self._rotation = new_position, new_rotation

    def attach(
        self,
        model: mujoco.MjModel,
        *,
        body: str | int | None = None,
        geom: str | int | None = None,
        site: str | int | None = None,
        offset: Sequence[float] = (0.0, 0.0, 0.0),
        rotation: Sequence[Sequence[float]] | None = None,
    ) -> asTriad:
        """Bind the sphere center to a body, geom, or site plus a local offset.

        Select exactly one target by name or integer ID. ``offset`` is the
        displacement from the target origin to the sphere center, expressed in
        the target's local coordinates in meters. ``rotation`` maps the triad's
        axes into that local frame.

        Call :meth:`update` after each ``mj_step`` or ``mj_forward`` to resolve
        the world pose, or pass data to :meth:`append_to_scene`. Validation errors
        preserve the previous attachment and world pose.
        """
        if not isinstance(model, mujoco.MjModel):
            raise TypeError("model must be a MuJoCo MjModel")
        targets = [
            (kind, value)
            for kind, value in (("body", body), ("geom", geom), ("site", site))
            if value is not None
        ]
        if len(targets) != 1:
            raise ValueError("attach requires exactly one body, geom, or site target")
        kind, target = targets[0]
        object_type = {
            "body": mujoco.mjtObj.mjOBJ_BODY,
            "geom": mujoco.mjtObj.mjOBJ_GEOM,
            "site": mujoco.mjtObj.mjOBJ_SITE,
        }[kind]
        if isinstance(target, str):
            object_id = mujoco.mj_name2id(model, object_type, target)
            if object_id < 0:
                raise ValueError(f"unknown {kind} name: {target!r}")
        elif isinstance(target, Integral) and not isinstance(target, (bool, np.bool_)):
            object_id = int(target)
            if not 0 <= object_id < getattr(model, "n" + kind):
                raise ValueError(
                    f"{kind} ID {object_id} is outside the model's valid range"
                )
        else:
            raise ValueError(f"{kind} target must be a name or integer ID")
        local_offset = _vector(offset, "offset")
        local_rotation = _rotation(rotation)
        self._attachment = _Attachment(
            model, kind, object_id, local_offset, local_rotation
        )
        return self

    def update(self, data: mujoco.MjData) -> asTriad:
        """Resolve the sphere center and orientation from the attached target.

        First update MuJoCo kinematics via ``mj_step`` or ``mj_forward``. ``data``
        must belong to the model supplied to :meth:`attach`. Fixed frames retain
        their explicit world pose.
        """
        binding = self._attachment
        if binding is None:
            return self
        if not isinstance(data, mujoco.MjData):
            raise TypeError("data must be a MuJoCo MjData")
        if data.model is not binding.model:
            raise ValueError("attachment data must belong to the model used in attach")
        positions, rotations = {
            "body": (data.xpos, data.xmat),
            "geom": (data.geom_xpos, data.geom_xmat),
            "site": (data.site_xpos, data.site_xmat),
        }[binding.kind]
        target_position = positions[binding.object_id]
        target_rotation = rotations[binding.object_id].reshape(3, 3)
        new_position = _vector(
            target_position + target_rotation @ binding.offset, "resolved position"
        )
        new_rotation = _rotation(target_rotation @ binding.rotation)
        self._position, self._rotation = new_position, new_rotation
        return self

    def detach(self) -> asTriad:
        """Stop following a target while preserving the last resolved world pose."""
        self._attachment: _Attachment | None = None
        return self

    def world_diameter(
        self,
        scene: mujoco.MjvScene | None = None,
        *,
        viewport_height: int | None = None,
    ) -> float:
        """Return the physical sphere diameter in meters: ``size / 1000``."""
        diameter = self._size * 0.001
        if not math.isfinite(diameter) or diameter > np.finfo(np.float32).max / 16:
            raise ValueError("physical size exceeds MuJoCo geometry range")
        return diameter

    def _in_front(self, scene: mujoco.MjvScene) -> bool:
        camera = _camera(scene)
        forward, _, _ = _basis(camera)
        return (
            float(np.dot(_room_point(scene, self._position) - camera.pos, forward)) > 0
        )

    def append_to_scene(
        self,
        scene: mujoco.MjvScene,
        *,
        data: mujoco.MjData | None = None,
        viewport_height: int | None = None,
    ) -> int:
        """Append this frame after ``mjv_updateScene`` and return slots used.

        :attr:`geom_count` accounts for the sphere and selected arrows. Endpoint
        text uses the separate :meth:`draw_labels` stage. Insufficient capacity
        raises ``ValueError`` while preserving the scene's geoms and count.

        Pass ``data`` to resolve an attachment immediately before rendering, or
        call ``update(data)`` before appending each simulation frame. Supports
        both rendered scenes and a passive viewer's ``user_scn``.
        """
        if data is not None:
            self.update(data)
        diameter = self.world_diameter()
        count = self.geom_count
        start = int(scene.ngeom)
        if start < 0 or start + count > scene.maxgeom:
            raise ValueError(
                f"asTriad needs {count} free scene geometry slots; {scene.maxgeom - start} available"
            )

        sphere = scene.geoms[start]
        self._init_geom(
            sphere,
            mujoco.mjtGeom.mjGEOM_SPHERE,
            (diameter * ORIGIN_RADIUS,) * 3,
            (0.96, 0.96, 1.0, 1.0),
        )
        triangle_positions, triangle_rotations, triangle_sizes = cone_triangles()
        shaft_length = AXIS_LENGTH * SHAFT_FRACTION * diameter
        slot = start + 1
        for axis in self._axes:
            index = _AXES.index(axis)
            arrow_rotation = self._rotation @ AXIS_ROTATIONS[index]
            self._init_geom(
                scene.geoms[slot],
                mujoco.mjtGeom.mjGEOM_CYLINDER,
                # mjv_initGeom takes model-style cylinder sizes (radius,
                # half-length) and expands them to rendering sizes (r, r, h).
                (diameter * SHAFT_RADIUS, shaft_length / 2, 0.0),
                _COLORS[index],
                position=self._position + arrow_rotation[:, 2] * shaft_length / 2,
                rotation=arrow_rotation,
            )
            slot += 1
            positions = self._position + diameter * (
                triangle_positions @ arrow_rotation.T
            )
            rotations = arrow_rotation @ triangle_rotations
            for position, rotation, size in zip(positions, rotations, triangle_sizes):
                self._init_geom(
                    scene.geoms[slot],
                    mujoco.mjtGeom.mjGEOM_TRIANGLE,
                    size * diameter,
                    _COLORS[index],
                    position=position,
                    rotation=rotation,
                )
                slot += 1
        scene.ngeom = start + count
        return count

    def _init_geom(
        self,
        geom: mujoco.MjvGeom,
        kind: mujoco.mjtGeom,
        size: Sequence[float],
        color: Sequence[float],
        *,
        position: Sequence[float] | None = None,
        rotation: np.ndarray | None = None,
    ) -> None:
        mujoco.mjv_initGeom(
            geom,
            kind,
            np.asarray(size, dtype=np.float64),
            self._position
            if position is None
            else np.asarray(position, dtype=np.float64),
            _IDENTITY.ravel() if rotation is None else rotation.ravel(),
            np.asarray(color, dtype=np.float32),
        )
        geom.category = mujoco.mjtCatBit.mjCAT_DECOR
        geom.objtype = mujoco.mjtObj.mjOBJ_UNKNOWN
        geom.objid = -1
        geom.segid = -1
        geom.emission = 0.25
        geom.specular = 0.25
        geom.shininess = 0.45

    def label_positions(
        self, scene: mujoco.MjvScene, *, viewport_height: int | None = None
    ) -> tuple[TriadLabel, ...]:
        """Return visible caption, frame-symbol and axis anchors and text colors.

        Use these anchors to place endpoint text in a renderer's own overlay.
        """
        if not (self._labels or self._caption):
            return ()
        diameter = self.world_diameter()
        if not self._in_front(scene):
            return ()
        camera = _camera(scene)
        _, right, up = _basis(camera)
        if scene.enabletransform:
            # A camera-facing offset transformed back to model coordinates.
            quaternion = np.asarray(scene.rotate, dtype=np.float64)
            transform = np.empty(9, dtype=np.float64)
            mujoco.mju_quat2Mat(transform, quaternion)
            right = transform.reshape(3, 3).T @ right
            up = transform.reshape(3, 3).T @ up
        origin = self._position - diameter * (0.8 * right + 0.95 * up)
        labels: list[TriadLabel] = []
        caption = self.label_anchor(up)
        if caption is not None:
            labels.append(caption)
        if not self._labels:
            return tuple(labels)
        if self._shows_frame_symbol:
            labels.append(
                TriadLabel("{" + self._name + "}", tuple(origin), (0.95, 0.97, 1.0))
            )
        for axis in self._axes:
            index = _AXES.index(axis)
            point = (
                self._position + self._rotation[:, index] * diameter * _LABEL_DISTANCE
            )
            labels.append(TriadLabel(axis.upper(), tuple(point), _TEXT_COLORS[index]))
        return tuple(labels)

    def draw_labels(
        self,
        scene: mujoco.MjvScene,
        viewport: mujoco.MjrRect,
        context: mujoco.MjrContext,
    ) -> int:
        """Draw endpoint text as a framebuffer overlay after ``mjr_render``.

        ``viewport`` uses framebuffer pixels and can be a sub-rectangle. Drawing
        uses MuJoCo's public ``mjr_label`` and the supplied viewport. Text appears
        over rendered geometry. Mono scenes are supported; render each eye's
        text overlay separately when integrating stereo.
        """
        if viewport.width <= 0 or viewport.height <= 0 or not (self._labels or self._caption):
            return 0
        if scene.stereo != mujoco.mjtStereo.mjSTEREO_NONE:
            raise ValueError(
                "draw_labels supports mono rendering; supply per-eye text overlays for stereo"
            )
        labels = self.label_positions(scene)
        if not labels:
            return 0
        camera = _camera(scene)
        forward, right, up = _basis(camera)
        halfwidth = float(
            camera.frustum_width
        ) or 0.5 * viewport.width / viewport.height * (
            camera.frustum_top - camera.frustum_bottom
        )
        drawn = 0
        for label in labels:
            relative = _room_point(scene, np.asarray(label.position)) - camera.pos
            depth = float(np.dot(relative, forward))
            if depth <= 0:
                continue
            x, y = float(np.dot(relative, right)), float(np.dot(relative, up))
            if not camera.orthographic:
                x *= camera.frustum_near / depth
                y *= camera.frustum_near / depth
            nx = (x - camera.frustum_center + halfwidth) / (2 * halfwidth)
            ny = (y - camera.frustum_bottom) / (
                camera.frustum_top - camera.frustum_bottom
            )
            if not (0 <= nx <= 1 and 0 <= ny <= 1):
                continue
            if label.anchor == "top":
                pixels = label_image(label.text, label.color, label.subtitle)
                height, width = pixels.shape[:2]
                rect = _caption_rect(viewport, nx, ny, width, height)
                if rect is not None:
                    rgb = np.ascontiguousarray(pixels[::-1]).reshape(-1)
                    mujoco.mjr_drawPixels(rgb, None, rect, context)
                    drawn += 1
                continue
            width = sum(int(context.charWidth[ord(char)]) for char in label.text) + 6
            height = int(context.charHeight) + 4
            left = round(viewport.left + nx * viewport.width - width / 2)
            bottom = round(viewport.bottom + ny * viewport.height - height / 2)
            left = max(viewport.left, min(left, viewport.left + viewport.width - width))
            bottom = max(
                viewport.bottom, min(bottom, viewport.bottom + viewport.height - height)
            )
            rect = mujoco.MjrRect(left, bottom, width, height)
            mujoco.mjr_label(
                rect,
                mujoco.mjtFont.mjFONT_NORMAL,
                label.text,
                0,
                0,
                0,
                0.25,
                *label.color,
                context,
            )
            drawn += 1
        return drawn


def _caption_rect(viewport: mujoco.MjrRect, x: float, y: float,
                  width: int, height: int) -> mujoco.MjrRect | None:
    bottom = round(viewport.bottom + y * viewport.height) - height
    if width > viewport.width or bottom < viewport.bottom:
        return None
    left = round(viewport.left + x * viewport.width - width / 2)
    left = max(viewport.left, min(left, viewport.left + viewport.width - width))
    return mujoco.MjrRect(left, bottom, width, height)


# Compatibility for existing clients; the canonical public class is asTriad.
AsTriad = asTriad
