"""Public-API integration with MuJoCo's native passive viewer.

An overlay owns ``viewer.user_scn`` and, when labels are enabled, the viewer's
image overlays. Combine multiple decoration systems through an explicit render
loop using the frame's scene and label methods.
"""

from __future__ import annotations

from collections.abc import Iterable

import mujoco
import numpy as np

from .core import asTriad, TriadLabel, _basis, _camera, _room_point


class TriadOverlay:
    """Keep one or more frames in a mono ``launch_passive`` viewer.

    Call ``update(viewer, data)`` after updating simulation kinematics, then
    ``viewer.sync()``. Attached frames resolve their target poses automatically;
    fixed world frames keep their explicit poses. Geometry capacity is taken
    from each frame's ``geom_count``. Labels use the public image-overlay API,
    which requires a viewer exposing ``set_images``.

    ``labels=False`` selects geometry rendering. asTriad controls each frame's
    axis and label visibility.
    This adapter owns and replaces ``viewer.user_scn`` on every update, plus
    the viewer's image overlays when ``labels=True``.
    """

    def __init__(
        self, model: mujoco.MjModel, frames: Iterable[asTriad], *, labels: bool = True
    ) -> None:
        if not isinstance(model, mujoco.MjModel):
            raise TypeError("model must be a MuJoCo MjModel")
        self._frames = tuple(frames)
        if not all(isinstance(frame, asTriad) for frame in self._frames):
            raise TypeError("frames must contain only asTriad instances")
        if not isinstance(labels, bool):
            raise ValueError("labels must be a boolean")
        self._model = model
        self._labels = labels
        # A zero category mask updates camera/frustum without copying model
        # geometry. Only one capacity slot is needed for this projection scene.
        self._projection = mujoco.MjvScene(model, maxgeom=1) if labels else None
        self._font = None
        self._image_cache: dict[tuple[str, tuple[float, float, float]], np.ndarray] = {}

    def update(self, viewer, data: mujoco.MjData) -> int:
        """Replace this viewer's triads and labels; return visual geom count.

        The method acquires the viewer's public lock for simulation reads and
        user-scene writes. Call it after leaving any enclosing ``viewer.lock()``
        block, then call ``viewer.sync()``. Label images are submitted after the
        lock is released. Capacity and label support are validated before
        replacing existing user geoms.
        """
        if not isinstance(data, mujoco.MjData) or data.model is not self._model:
            raise ValueError(
                "overlay data must belong to the model passed to TriadOverlay"
            )
        scene = getattr(viewer, "user_scn", None)
        if scene is None or not callable(getattr(viewer, "lock", None)):
            raise ValueError("viewer must expose user_scn and lock()")
        if self._labels and not callable(getattr(viewer, "set_images", None)):
            raise ValueError(
                "this MuJoCo viewer has no set_images API; use labels=False for geometry only"
            )
        count = sum(frame.geom_count for frame in self._frames)
        with viewer.lock():
            if count > scene.maxgeom:
                raise ValueError(
                    f"asTriad needs {count} viewer geometry slots; {scene.maxgeom} available"
                )
            for frame in self._frames:
                frame.world_diameter()  # Validate dimensions before clearing.
                frame.update(data)
            images = self._label_images(viewer, data) if self._labels else None
            scene.ngeom = 0
            for frame in self._frames:
                frame.append_to_scene(scene)
        # set_images handles its own native synchronization. Keep this outside
        # viewer.lock() so different viewer implementations need no reentrant lock.
        if images is not None:
            viewer.set_images(images)
        return count

    def _label_images(self, viewer, data: mujoco.MjData):
        if not any(frame.labels for frame in self._frames):
            return []
        viewport = getattr(viewer, "viewport", None)
        if viewport is None or viewport.width <= 0 or viewport.height <= 0:
            return []
        scene = self._projection
        mujoco.mjv_updateScene(
            self._model, data, viewer.opt, None, viewer.cam, 0, scene
        )
        camera = _camera(scene)
        forward, right, up = _basis(camera)
        span = float(camera.frustum_top - camera.frustum_bottom)
        halfwidth = (
            float(camera.frustum_width) or 0.5 * viewport.width / viewport.height * span
        )
        images = []
        for frame in self._frames:
            for label in frame.label_positions(scene):
                relative = _room_point(scene, np.asarray(label.position)) - camera.pos
                depth = float(np.dot(relative, forward))
                if depth <= 0:
                    continue
                x, y = float(np.dot(relative, right)), float(np.dot(relative, up))
                if not camera.orthographic:
                    x *= camera.frustum_near / depth
                    y *= camera.frustum_near / depth
                nx = (x - camera.frustum_center + halfwidth) / (2 * halfwidth)
                ny = (y - camera.frustum_bottom) / span
                if not (0 <= nx <= 1 and 0 <= ny <= 1):
                    continue
                pixels = self._label_image(label)
                height, width = pixels.shape[:2]
                if width > viewport.width or height > viewport.height:
                    continue
                left = round(viewport.left + nx * viewport.width - width / 2)
                bottom = round(viewport.bottom + ny * viewport.height - height / 2)
                left = max(
                    viewport.left, min(left, viewport.left + viewport.width - width)
                )
                bottom = max(
                    viewport.bottom,
                    min(bottom, viewport.bottom + viewport.height - height),
                )
                images.append((mujoco.MjrRect(left, bottom, width, height), pixels))
        return images

    def _label_image(self, label: TriadLabel) -> np.ndarray:
        key = label.text, label.color
        cached = self._image_cache.get(key)
        if cached is not None:
            return cached
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError as error:
            raise ImportError(
                "native viewer labels require Pillow; reinstall asTriad or use labels=False"
            ) from error
        if self._font is None:
            self._font = ImageFont.load_default(size=20)
        bounds = self._font.getbbox(label.text)
        padding = 4
        size = (
            bounds[2] - bounds[0] + 2 * padding,
            bounds[3] - bounds[1] + 2 * padding,
        )
        image = Image.new("RGB", size, (17, 21, 28))
        color = tuple(int(round(channel * 255)) for channel in label.color)
        ImageDraw.Draw(image).text(
            (padding - bounds[0], padding - bounds[1]),
            label.text,
            font=self._font,
            fill=color,
        )
        pixels = np.asarray(image).copy()
        self._image_cache[key] = pixels
        return pixels
