"""Mechanical device reference points and orientation, independent of pixels."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
from typing import Any, Mapping

from .geometry import Transform, finite_number


class Orientation(str, Enum):
    """Names follow UIKit UIInterfaceOrientation, not UIDeviceOrientation.

    In LANDSCAPE_LEFT the device's portrait top points to the viewer's right;
    portrait_from_display is Rz(+90°). LANDSCAPE_RIGHT is the opposite.
    """

    PORTRAIT = "portrait"
    PORTRAIT_UPSIDE_DOWN = "portrait_upside_down"
    LANDSCAPE_LEFT = "landscape_left"
    LANDSCAPE_RIGHT = "landscape_right"

    @property
    def is_landscape(self) -> bool:
        return self in (self.LANDSCAPE_LEFT, self.LANDSCAPE_RIGHT)

    @property
    def portrait_from_display(self) -> Transform:
        rotations = {
            self.PORTRAIT: ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
            self.PORTRAIT_UPSIDE_DOWN: ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),
            self.LANDSCAPE_LEFT: ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
            self.LANDSCAPE_RIGHT: ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),
        }
        return Transform.from_rotation_translation(rotations[self])


def frame_id(device_id: str, coordinate: str) -> str:
    if not isinstance(device_id, str) or not device_id.strip() or ":" in device_id:
        raise ValueError("device_id must be a nonempty string without ':'")
    if not isinstance(coordinate, str) or not coordinate.strip() or ":" in coordinate:
        raise ValueError("coordinate must be a nonempty string without ':'")
    return f"{device_id}:{coordinate}"


@dataclass(frozen=True)
class DeviceProfile:
    """Measured, nominal or explicitly illustrative mechanical dimensions.

    Width and height are measured in native portrait orientation, from the
    body's bounding rectangle, excluding buttons. ``screen_to_back_m`` is the
    distance from the screen reference surface to the flat back plane, excluding
    camera bumps. A default profile is *illustrative*, never measured implicitly.
    """

    device_id: str
    model: str
    width_m: float
    height_m: float
    screen_to_back_m: float
    orientation: Orientation = Orientation.LANDSCAPE_LEFT
    measurement_status: str = "illustrative"

    def __post_init__(self) -> None:
        frame_id(self.device_id, "01")
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("model must be a nonempty string")
        for name in ("width_m", "height_m", "screen_to_back_m"):
            value = finite_number(getattr(self, name), name)
            if value <= 0:
                raise ValueError(f"{name} must be positive")
            object.__setattr__(self, name, value)
        object.__setattr__(self, "orientation", Orientation(self.orientation))
        if self.measurement_status not in {"illustrative", "nominal", "measured"}:
            raise ValueError("measurement_status must be illustrative, nominal or measured")

    @property
    def display_width_m(self) -> float:
        return self.height_m if self.orientation.is_landscape else self.width_m

    @property
    def display_height_m(self) -> float:
        return self.width_m if self.orientation.is_landscape else self.height_m

    def frame(self, coordinate: str) -> str:
        return frame_id(self.device_id, coordinate)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "0.1", "unit": "m", "device_id": self.device_id,
            "model": self.model, "width_m": self.width_m, "height_m": self.height_m,
            "screen_to_back_m": self.screen_to_back_m, "orientation": self.orientation.value,
            "measurement_status": self.measurement_status,
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=indent)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceProfile:
        if data.get("schema_version") != "0.1":
            raise ValueError("unsupported or missing schema_version (expected '0.1')")
        if data.get("unit") != "m":
            raise ValueError("unit must be 'm'; conversion must be explicit")
        names = ("device_id", "model", "width_m", "height_m", "screen_to_back_m", "orientation", "measurement_status")
        missing = [name for name in names if name not in data]
        if missing:
            raise ValueError(f"missing profile fields: {', '.join(missing)}")
        return cls(**{name: data[name] for name in names})

    @classmethod
    def from_json(cls, text: str) -> DeviceProfile:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("profile JSON must contain an object")
        return cls.from_dict(data)
