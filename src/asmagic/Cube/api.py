"""Public native-viewer integration for XML files and existing simulations."""

from __future__ import annotations

from numbers import Integral
from os import PathLike
from pathlib import Path

import mujoco

from .demo import Viewer as _NativeViewer
from .geometry import CubeSpec


class Viewer:
    """A MuJoCo window with the printable navigation cube in its upper right.

    Pass an MJCF path or an existing ``MjModel`` and its ``MjData``. Existing
    objects are borrowed directly; opening, editing cube dimensions and calling
    ``sync`` never step or reset their simulation. Call from the main thread.

    ``with Viewer(model, data) as viewer:`` manages the native window and GPU
    resources. Inside the loop, advance your simulation and call ``viewer.sync``.
    With no model, the window displays an asTriad frame at the world origin.
    """

    def __init__(self, model: mujoco.MjModel | str | PathLike | None = None,
                 data: mujoco.MjData | None = None, *, size: float = 40,
                 spec: CubeSpec | None = None, width: int = 1200,
                 height: int = 800, output: str | Path = "exports/asCube.stl",
                 marker_layout=None, show_markers=None,
                 **cube_parameters):
        if spec is not None and (size != 40 or cube_parameters):
            raise ValueError("pass either spec or size/geometry parameters")
        if spec is not None and not isinstance(spec, CubeSpec):
            raise TypeError("spec must be a CubeSpec")
        if spec is None and (size != 40 or cube_parameters):
            spec = CubeSpec(size=size, **cube_parameters)
        for name, value in (("width", width), ("height", height)):
            if isinstance(value, bool) or not isinstance(value, Integral) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if isinstance(model, (str, PathLike)):
            if data is not None:
                raise ValueError("data can only accompany an existing MjModel")
            self._native = _NativeViewer(spec, model_path=model, output=output,
                                         width=int(width), height=int(height), marker_layout=marker_layout,
                                         show_markers=show_markers)
        elif model is None or isinstance(model, mujoco.MjModel):
            self._native = _NativeViewer(spec, model=model, data=data, output=output,
                                         width=int(width), height=int(height), marker_layout=marker_layout,
                                         show_markers=show_markers)
        else:
            raise TypeError("model must be an MJCF path, an MjModel, or None")

    @property
    def model(self) -> mujoco.MjModel:
        return self._native.model

    @property
    def data(self) -> mujoco.MjData:
        return self._native.data

    @property
    def camera(self) -> mujoco.MjvCamera:
        """The window's public MuJoCo free camera."""
        return self._native.camera

    @property
    def spec(self) -> CubeSpec:
        """Current immutable geometry specification, including edited size."""
        return self._native.spec

    @property
    def paused(self) -> bool:
        """Pause state for ``launch``/``run`` convenience stepping."""
        return self._native.paused

    @paused.setter
    def paused(self, value: bool) -> None:
        self._native.paused = bool(value)

    def open(self) -> Viewer:
        self._native.open()
        return self

    def __enter__(self) -> Viewer:
        return self.open()

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def is_running(self) -> bool:
        return self._native.is_running()

    def sync(self) -> bool:
        """Render the current data and process input, without advancing physics."""
        return self._native.sync()

    def set_size(self, size: float) -> None:
        """Change the cube's opposite-face distance in mm, retaining the scene."""
        if not self._native.change(size=size):
            raise ValueError(self._native.status)

    def export_stl(self, path: str | Path | None = None) -> Path:
        """Export the current navigation cube in millimeters for printing."""
        return self._native.cube.export_stl(self._native.output if path is None else path)

    def set_markers(self, visible: bool) -> None:
        """Toggle the selected marker design on the navigation cube and loaded asCube scene."""
        if not self._native.set_markers(visible):
            raise ValueError(self._native.status)

    def export_mjcf(self, path: str | Path = "asCube.xml") -> Path:
        return self._native.cube.export_mjcf(path)

    def close(self) -> None:
        """Close this window; existing MuJoCo model/data remain caller-owned."""
        self._native.close()

    def run(self, *, max_frames: int | None = None, capture: str | Path | None = None) -> None:
        """Run the window and advance a loaded model at its simulation timestep."""
        self._native.run(max_frames=max_frames, capture=capture, auto_step=True)


def launch(model: mujoco.MjModel | str | PathLike | None = None,
           data: mujoco.MjData | None = None, *, max_frames: int | None = None,
           capture: str | Path | None = None, **options) -> None:
    """Open an MJCF file or existing model/data with navigation and real-time stepping.

    ``launch("scene.xml")`` and ``launch(model, data)`` use the same native
    viewer. For an existing simulation loop, use the ``Viewer`` context manager
    so that your loop retains exclusive control over ``mj_step``.
    """
    Viewer(model, data, **options).run(max_frames=max_frames, capture=capture)
