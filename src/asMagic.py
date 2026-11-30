"""Unified public API for the asMagic Python SDK."""

from importlib import import_module
from typing import TYPE_CHECKING

from asmagic import *  # noqa: F403
from asmagic import __all__ as _stream_exports

if TYPE_CHECKING:
    from asmagic import Cube as Cube, Device as Device, Triad as Triad
    from asmagic import Cube as asCube, Device as asDevice, Triad as asTriad

_components = {
    "asDevice": "Device",
    "asTriad": "Triad",
    "asCube": "Cube",
    "Device": "Device",
    "Triad": "Triad",
    "Cube": "Cube",
}
__all__ = [*_stream_exports, *_components]


def __getattr__(name: str):
    if name in _components:
        module = import_module(f"asmagic.{_components[name]}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
