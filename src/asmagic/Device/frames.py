"""Resolve registered model frames into callable, metric rigid transforms.

``iPhone17Pro_01`` is a model definition, not a live device pose. The two-digit
code preserves its leading zero: ``0X`` identifies body/reference frames and
``1X`` component references. Primes are registered subframe names, not powers.
All returned matrices map column vectors and store translation in metres.
"""

from __future__ import annotations

from dataclasses import dataclass
from numbers import Integral
import re
from typing import Iterable, Mapping

from .catalog import UnknownDefinitionError, get_model
from .geometry import Transform, Vector3, finite_number
from .graph import UnknownTransformError
from .profile import Orientation


class UndefinedFrameError(UnknownTransformError):
    """A registered role or reserved name has no assigned geometric frame."""


class MissingFrameParameterError(UnknownTransformError):
    """A geometric frame needs an explicit dimension or calibrated transform."""


_PRIMES = str.maketrans({"′": "'", "″": "''", "‴": "'''"})
_SHORT_NAME = re.compile(r"[0-9]{2}'{0,3}", re.ASCII)
_FULL_NAME = re.compile(r"([A-Za-z][A-Za-z0-9]*)_([0-9]{2}'{0,3})", re.ASCII)


@dataclass(frozen=True)
class ResolvedFrame:
    """One model frame resolved at an explicit displayed orientation.

    ``T_01_from_frame`` maps points in this frame into the same device's 01.
    A world/device tracking pose is deliberately a separate input.
    """

    canonical_name: str
    orientation: Orientation
    definition_revision: int
    T_01_from_frame: Transform

    @property
    def origin_in_01_m(self) -> Vector3:
        return self.T_01_from_frame.translation


class DeviceFrames:
    """Callable named frames for one model, revision and display orientation.

    ``transform(target="01", source="04")`` returns ``T_01_from_04``.
    It does not locate an actual phone in the world. ``T_01_from_00`` is the
    optional user/session frame; its local default is identity. Calibrated
    ``transforms_01_from_frame`` are expressed in this instance's *current* 01
    orientation and may only locate already-defined optical subframes. Reserved
    names and role-only sensors cannot be assigned geometry through overrides.

    Omitting revision selects the model's latest definition. Rear component frames are mechanical cover/window centres.
    Their axes match 03. Its 03 axes are right, up and outward as viewed
    from the rear, with the same physical up direction as the displayed UI.
    For current profiles, the 04 origin is the UI canvas pixel-grid outer
    top-left, using the full active display rectangle unless
    ``ui_viewport_native_m=(left, top, right, bottom)`` supplies actual canvas
    bounds. These are native-portrait body-drawing u/v distances in metres.
    The viewport must lie within the active display rectangle; it is not
    inferred from a device model, safe area or running app.

    Historical iPhone17Pro revision 1 needs an explicit
    ``screen_to_back_m`` to resolve 03. A supplied dimension cannot replace a
    fixed datum distance in revisions 2 and later. Product thickness is never silently
    substituted for an unassigned datum distance.
    """

    def __init__(
        self,
        model_key: str = "iPhone17Pro",
        *,
        orientation: Orientation | str = Orientation.LANDSCAPE_LEFT,
        revision: int | None = None,
        screen_to_back_m: float | None = None,
        T_01_from_00: Transform | None = None,
        transforms_01_from_frame: Mapping[str, Transform] | None = None,
        ui_viewport_native_m: Iterable[float] | None = None,
    ) -> None:
        self._model = get_model(model_key, revision=revision)
        self._model_key = model_key
        self._revision = self._model["definition_revision"]
        self._orientation = Orientation(orientation)
        origin04 = self._model["frame_definitions"].get("04", {}).get("origin") or {}
        self._ui_bounds_native_m: tuple[float, ...] | None = None
        if origin04.get("rule") == "ui_canvas_pixel_grid_top_left_on_screen_plane":
            active = self._validated_bounds(origin04["active_bounds_native_m"])
            viewport = active if ui_viewport_native_m is None else self._validated_bounds(ui_viewport_native_m)
            if (viewport[0] < active[0] - 1e-12 or viewport[1] < active[1] - 1e-12
                    or viewport[2] > active[2] + 1e-12 or viewport[3] > active[3] + 1e-12):
                raise ValueError("ui_viewport_native_m must lie within the active display bounds")
            self._ui_bounds_native_m = viewport
        elif ui_viewport_native_m is not None:
            raise ValueError("ui_viewport_native_m requires a UI-canvas 04 definition (revision 3 or later)")
        if screen_to_back_m is not None:
            screen_to_back_m = finite_number(screen_to_back_m, "screen_to_back_m")
            if screen_to_back_m <= 0:
                raise ValueError("screen_to_back_m must be positive")
            nominal = self._model["dimensions"].get("screen_to_back_m")
            if nominal is not None and abs(screen_to_back_m - nominal) > 1e-12:
                raise ValueError("screen_to_back_m is fixed by this definition revision")
        self._screen_to_back_m = screen_to_back_m
        if T_01_from_00 is not None and not isinstance(T_01_from_00, Transform):
            raise TypeError("T_01_from_00 must be a Transform")
        self._T_01_from_00 = T_01_from_00 or Transform.identity()
        self._overrides: dict[str, Transform] = {}
        if transforms_01_from_frame is not None:
            if not isinstance(transforms_01_from_frame, Mapping):
                raise TypeError("transforms_01_from_frame must be a mapping")
            for name, transform in transforms_01_from_frame.items():
                code, definition = self._definition(name)
                self._require_geometry(definition)
                if definition["status"] != "defined" or definition.get("geometry_scope") != "abstract_optical_convention":
                    raise ValueError("calibrated overrides require an already-defined optical subframe")
                if not isinstance(transform, Transform):
                    raise TypeError("calibrated frame overrides must be Transform values")
                if code in self._overrides:
                    raise ValueError(f"duplicate calibrated override for {definition['definition_name']}")
                self._overrides[code] = transform

    @property
    def model_key(self) -> str:
        return self._model_key

    @property
    def orientation(self) -> Orientation:
        return self._orientation

    @property
    def definition_revision(self) -> int:
        return self._revision

    @property
    def ui_viewport_native_m(self) -> tuple[float, ...] | None:
        """Declared canvas bounds in native-portrait body-drawing u/v metres."""
        return self._ui_bounds_native_m

    @property
    def ui_canvas_size_m(self) -> tuple[float, float]:
        """Canvas width and height at the current displayed orientation."""
        _, width, height = self._ui_canvas_geometry()
        return width, height

    @staticmethod
    def _validated_bounds(bounds: Iterable[float]) -> tuple[float, ...]:
        values = tuple(finite_number(value, "UI viewport bound") for value in bounds)
        if len(values) != 4:
            raise ValueError("UI viewport bounds must contain left, top, right, bottom")
        left, top, right, bottom = values
        if left < 0 or top < 0 or right <= left or bottom <= top:
            raise ValueError("UI viewport bounds must have nonnegative left/top and positive width/height")
        return values

    def _ui_canvas_geometry(self) -> tuple[Vector3, float, float]:
        if self._ui_bounds_native_m is None:
            raise ValueError("pixel mapping requires a UI-canvas 04 definition (revision 3 or later)")
        left, top, right, bottom = self._ui_bounds_native_m
        width = self._model["dimensions"]["width_m"]
        height = self._model["dimensions"]["height_m"]
        current_from_portrait = self.orientation.portrait_from_display.inverse()
        corners = tuple(current_from_portrait.apply_point((u - width / 2, height / 2 - v, 0))
                        for u, v in ((left, top), (right, top), (right, bottom), (left, bottom)))
        xmin, xmax = min(p[0] for p in corners), max(p[0] for p in corners)
        ymin, ymax = min(p[1] for p in corners), max(p[1] for p in corners)
        return (xmin, ymax, 0), xmax - xmin, ymax - ymin

    @staticmethod
    def _pixel_canvas_size(canvas_size_px: Iterable[int]) -> tuple[int, int]:
        values = tuple(canvas_size_px)
        if len(values) != 2 or any(isinstance(value, bool) or not isinstance(value, Integral)
                                   or value <= 0 for value in values):
            raise ValueError("canvas_size_px must contain positive integer width and height")
        return int(values[0]), int(values[1])

    def _definition(self, name: str) -> tuple[str, dict]:
        if not isinstance(name, str):
            raise ValueError("frame must be a two-digit code or a full canonical definition name")
        canonical = name.translate(_PRIMES)
        if _SHORT_NAME.fullmatch(canonical):
            code = canonical
        else:
            match = _FULL_NAME.fullmatch(canonical)
            if match is None:
                raise ValueError("frame must be a two-digit code or a full canonical definition name")
            model_key, code = match.groups()
            if model_key != self.model_key:
                raise ValueError(f"frame belongs to model {model_key!r}, expected {self.model_key!r}")
        definition = self._model["frame_definitions"].get(code)
        if definition is None:
            raise UnknownDefinitionError(
                f"{self.model_key}_{code} is not registered at revision {self.definition_revision}"
            )
        if definition["definition_name"] != f"{self.model_key}_{code}":
            raise ValueError("registered frame name does not match its model and code")
        return code, definition

    @staticmethod
    def _require_geometry(definition: dict) -> None:
        if definition["status"] in {"reserved", "role_only"}:
            raise UndefinedFrameError(
                f"{definition['definition_name']} is {definition['status']}; "
                "its physical origin and axes are unassigned"
            )

    def _rotation(self, definition: dict) -> tuple[tuple[float, ...], ...]:
        axes = definition.get("axes") or {}
        if axes.get("rotation_in_01") is not None:
            return tuple(tuple(row) for row in axes["rotation_in_01"])
        if axes.get("rotation_in_portrait_01") is not None:
            portrait_from_frame = Transform.from_rotation_translation(axes["rotation_in_portrait_01"])
            current_from_frame = self.orientation.portrait_from_display.inverse() @ portrait_from_frame
            return tuple(row[:3] for row in current_from_frame.matrix[:3])
        display_axes = (axes.get("x"), axes.get("y"), axes.get("z"))
        if axes.get("same_as") == f"{self.model_key}_01" or display_axes == (
            "display_right", "display_up", "screen_outward"
        ):
            return ((1, 0, 0), (0, 1, 0), (0, 0, 1))
        raise MissingFrameParameterError(
            f"{definition['definition_name']} needs a calibrated transforms_01_from_frame entry"
        )

    def _transform_in_01(self, code: str, definition: dict) -> Transform:
        self._require_geometry(definition)
        if code in self._overrides:
            return self._overrides[code]
        if code == "00":
            return self._T_01_from_00
        if code == "01":
            return Transform.identity()
        if code == "02":
            return Transform.from_rotation_translation(((1, 0, 0), (0, -1, 0), (0, 0, -1)))
        origin = definition.get("origin") or {}
        position = origin.get("position_in_01_m")
        portrait_position = origin.get("position_in_portrait_01_m")
        if portrait_position is not None:
            position = self.orientation.portrait_from_display.inverse().apply_point(portrait_position)
        if position is not None:
            return Transform.from_rotation_translation(self._rotation(definition), position)
        rule = origin.get("rule")
        if rule == "ui_canvas_pixel_grid_top_left_on_screen_plane":
            canvas_origin, _, _ = self._ui_canvas_geometry()
            return Transform.from_rotation_translation(self._rotation(definition), canvas_origin)
        if rule == "back_datum_center":
            distance = self._screen_to_back_m
            if distance is None:
                distance = self._model["dimensions"].get("screen_to_back_m")
            if distance is None:
                raise MissingFrameParameterError(
                    f"{definition['definition_name']} requires screen_to_back_m; "
                    "body thickness is not an assigned datum distance in this revision"
                )
            distance = finite_number(distance, "screen_to_back_m")
            if distance <= 0:
                raise ValueError("screen_to_back_m must be positive")
            return Transform.from_rotation_translation(self._rotation(definition), (0, 0, -distance))
        if rule == "display_oriented_body_rectangle_top_left_on_screen_plane":
            width = self._model["dimensions"]["width_m"]
            height = self._model["dimensions"]["height_m"]
            display_width, display_height = (height, width) if self.orientation.is_landscape else (width, height)
            return Transform.from_rotation_translation(
                self._rotation(definition), (-display_width / 2, display_height / 2, 0)
            )
        raise MissingFrameParameterError(
            f"{definition['definition_name']} has no known transform to 01; "
            "supply its calibrated transforms_01_from_frame entry"
        )

    def resolve_frame(self, name: str) -> ResolvedFrame:
        """Resolve a registered short code or full name; unknowns never become I."""
        code, definition = self._definition(name)
        return ResolvedFrame(
            canonical_name=definition["definition_name"],
            orientation=self.orientation,
            definition_revision=self.definition_revision,
            T_01_from_frame=self._transform_in_01(code, definition),
        )

    def transform(self, target: str = "01", source: str = "01") -> Transform:
        """Return ``T_target_from_source`` with both frames fully resolved."""
        target_frame = self.resolve_frame(target)
        source_frame = self.resolve_frame(source)
        return target_frame.T_01_from_frame.inverse() @ source_frame.T_01_from_frame

    def transform_point(self, target: str, source: str, point: Iterable[float]) -> Vector3:
        """Transform a point in metres; translation acts on the point."""
        return self.transform(target=target, source=source).apply_point(point)

    def pixel_to_frame(
        self, pixel: Iterable[float], *, canvas_size_px: Iterable[int], target: str = "01"
    ) -> Vector3:
        """Map continuous UI pixel-grid coordinates to a metric frame.

        (0,0) is the outer canvas corner; pixel (i,j)'s centre is (i+.5,j+.5).
        +u is right and +v down. Pass the current canvas's width and height in
        pixels. Coordinates outside the canvas are allowed without clipping.
        This is an affine screen-plane mapping, not a camera projection.
        """
        values = tuple(finite_number(value, "pixel coordinate") for value in pixel)
        if len(values) != 2:
            raise ValueError("pixel must contain two grid coordinates (u,v)")
        width_px, height_px = self._pixel_canvas_size(canvas_size_px)
        _, width_m, height_m = self._ui_canvas_geometry()
        point_in_04 = (values[0] * width_m / width_px, -values[1] * height_m / height_px, 0)
        return self.transform_point(target, "04", point_in_04)

    def frame_to_pixel(
        self, point: Iterable[float], *, canvas_size_px: Iterable[int], source: str = "01"
    ) -> tuple[float, float]:
        """Invert the affine UI-plane mapping; reject off-plane 3D points.

        Returned coordinates use the same corner/centre grid convention as
        pixel_to_frame. Results outside the canvas are allowed, not clipped.
        """
        width_px, height_px = self._pixel_canvas_size(canvas_size_px)
        _, width_m, height_m = self._ui_canvas_geometry()
        x, y, z = self.transform_point("04", source, point)
        if abs(z) > 1e-9:
            raise ValueError("point must lie on the UI canvas plane; project 3D points explicitly")
        return x * width_px / width_m, -y * height_px / height_m

    def world_from_frame(self, source: str, *, world_from_01: Transform) -> Transform:
        """Compose an explicitly supplied measured/tracked device pose.

        The caller supplies ``T_world_from_01`` for this same device, instant
        and displayed orientation. No world pose is inferred from the model.
        """
        if not isinstance(world_from_01, Transform):
            raise TypeError("world_from_01 must be a Transform")
        return world_from_01 @ self.resolve_frame(source).T_01_from_frame


def resolve_frame(
    name: str,
    *,
    orientation: Orientation | str = Orientation.LANDSCAPE_LEFT,
    revision: int | None = None,
    screen_to_back_m: float | None = None,
    T_01_from_00: Transform | None = None,
    transforms_01_from_frame: Mapping[str, Transform] | None = None,
    ui_viewport_native_m: Iterable[float] | None = None,
) -> ResolvedFrame:
    """Resolve a full definition name without inferring any live world pose."""
    if not isinstance(name, str):
        raise ValueError("name must be a full canonical definition name")
    match = _FULL_NAME.fullmatch(name.translate(_PRIMES))
    if match is None:
        raise ValueError("name must be a full canonical definition name")
    model_key, _ = match.groups()
    return DeviceFrames(
        model_key, orientation=orientation, revision=revision,
        screen_to_back_m=screen_to_back_m, T_01_from_00=T_01_from_00,
        transforms_01_from_frame=transforms_01_from_frame,
        ui_viewport_native_m=ui_viewport_native_m,
    ).resolve_frame(name)
