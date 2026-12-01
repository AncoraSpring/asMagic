"""asDevice draft-v0.1 spatial API. Pure Python, with explicit unknown poses."""

from .geometry import CameraIntrinsics, OpticalRay, Transform, mirror_pixel_x
from .graph import FrameGraph, UnknownTransformError, device_graph
from .profile import DeviceProfile, Orientation, frame_id
from .catalog import (
    UnknownDefinitionError, get_definition, get_model, list_definitions, list_models,
    normalize_definition_name,
)
from .frames import (
    DeviceFrames, MissingFrameParameterError, ResolvedFrame, UndefinedFrameError,
    resolve_frame,
)
from .world import DeviceWorld
from .mujoco import mujoco_body_xml

__version__ = "0.3.2a1"
__all__ = [
    "CameraIntrinsics", "DeviceProfile", "FrameGraph", "OpticalRay", "Orientation",
    "Transform", "UnknownTransformError", "device_graph", "frame_id", "mirror_pixel_x",
    "UnknownDefinitionError", "get_definition", "get_model", "list_definitions", "list_models",
    "normalize_definition_name",
    "DeviceFrames", "DeviceWorld", "MissingFrameParameterError", "ResolvedFrame", "UndefinedFrameError",
    "resolve_frame",
    "mujoco_body_xml",
]
