"""Unified public API for the asMagic Python SDK."""

from importlib import import_module
from typing import TYPE_CHECKING

from asmagic import *  # noqa: F403
from asmagic import __all__ as _stream_exports

if TYPE_CHECKING:
    from asmagic import Cube as Cube, Device as Device, Triad as Triad

_components = ("Device", "Triad", "Cube")
__all__ = [*_stream_exports, *_components]


def __getattr__(name: str):
    if name in _components:
        module = import_module(f"asmagic.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
