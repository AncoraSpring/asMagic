"""Small native MuJoCo viewer with clickable axis controls.

This module appends a triad after MuJoCo updates its visual scene on each frame.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import struct
import zlib

import glfw
import mujoco
import numpy as np

from .core import asTriad


DEMO_XML = """
<mujoco model="asTriad demo">
  <visual>
    <global offwidth="1920" offheight="1200"/>
    <quality shadowsize="2048" offsamples="4"/>
    <headlight ambient="0.5 0.5 0.5" diffuse="0.7 0.7 0.7"/>
    <rgba haze="0.065 0.08 0.11 1"/>
  </visual>
  <asset>
    <texture name="grid" type="2d" builtin="checker" rgb1="0.15 0.18 0.23"
             rgb2="0.12 0.15 0.20" width="512" height="512"/>
    <material name="floor" texture="grid" texrepeat="20 20" reflectance="0"/>
  </asset>
  <worldbody>
    <light pos="0 -0.4 0.8" dir="0 0 -1"/>
    <geom name="reference_floor" type="plane" size="0.5 0.5 0.001" material="floor"
          pos="0 0 -0.001"/>
    <body name="reference_block" pos="0.13 0.10 0.025">
      <geom type="box" size="0.025 0.025 0.025" rgba="0.36 0.42 0.52 1"/>
    </body>
  </worldbody>
</mujoco>
"""


def make_camera(distance: float = 0.55, orthographic: bool = False) -> mujoco.MjvCamera:
    camera = mujoco.MjvCamera()
    mujoco.mjv_defaultCamera(camera)
    camera.lookat[:] = (0.025, 0.025, 0.045)
    camera.distance = distance
    camera.azimuth = 135
    camera.elevation = -28
    camera.orthographic = orthographic
    return camera


def load_model(path: str | None = None) -> tuple[mujoco.MjModel, mujoco.MjData]:
    model = (
        mujoco.MjModel.from_xml_path(str(Path(path).resolve()))
        if path
        else mujoco.MjModel.from_xml_string(DEMO_XML)
    )
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return model, data


def update_projection(
    model: mujoco.MjModel, camera: mujoco.MjvCamera, perspective_fovy: float
) -> None:
    """Apply a free camera's projection to MuJoCo's actual visual settings.

    Free cameras read the model's global projection flag. In orthographic mode
    fovy is a world-space vertical span, so match the perspective look-at plane.
    Updating this each frame also makes the scroll-wheel zoom work in both modes.
    """
    model.vis.global_.orthographic = camera.orthographic
    model.vis.global_.fovy = (
        2 * camera.distance * math.tan(math.radians(perspective_fovy) / 2)
        if camera.orthographic
        else perspective_fovy
    )


def write_png(path: str | Path, pixels: np.ndarray) -> None:
    """Write Renderer RGB pixels to a PNG file."""
    height, width, channels = pixels.shape
    if channels != 3 or pixels.dtype != np.uint8:
        raise ValueError("Expected uint8 RGB image")

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + row.tobytes() for row in pixels)
    output = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(output)


def screenshot(
    model: mujoco.MjModel,
    data: mujoco.MjData,
    triad: asTriad,
    camera: mujoco.MjvCamera,
    path: str | Path,
    width: int = 1200,
    height: int = 800,
) -> None:
    settings = model.vis.global_
    original = (
        settings.offwidth,
        settings.offheight,
        settings.fovy,
        settings.orthographic,
    )
    settings.offwidth = max(width, settings.offwidth)
    settings.offheight = max(height, settings.offheight)
    gl_context = mujoco.GLContext(width, height)
    context = None
    try:
        gl_context.make_current()
        update_projection(model, camera, float(model.vis.global_.fovy))
        context = mujoco.MjrContext(model, mujoco.mjtFontScale.mjFONTSCALE_150)
        mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, context)
        scene = mujoco.MjvScene(
            model, maxgeom=max(1000, model.ngeom + model.nsite + triad.geom_count + 128)
        )
        mujoco.mjv_updateScene(
            model,
            data,
            mujoco.MjvOption(),
            None,
            camera,
            mujoco.mjtCatBit.mjCAT_ALL,
            scene,
        )
        triad.append_to_scene(scene)
        viewport = mujoco.MjrRect(0, 0, width, height)
        mujoco.mjr_render(viewport, scene, context)
        triad.draw_labels(scene, viewport, context)
        pixels = np.empty((height, width, 3), dtype=np.uint8)
        mujoco.mjr_readPixels(pixels, None, viewport, context)
        write_png(path, np.flipud(pixels))
    finally:
        if context:
            context.free()
        gl_context.free()
        settings.offwidth, settings.offheight, settings.fovy, settings.orthographic = (
            original
        )


def _move_camera(model, action, dx, dy, scene, camera) -> None:
    """MuJoCo 3.17 removed the scene argument used by earlier 3.x versions."""
    try:
        mujoco.mjv_moveCamera(model, action, dx, dy, camera)
    except TypeError:
        mujoco.mjv_moveCamera(model, action, dx, dy, scene, camera)


@dataclass(frozen=True)
class _Button:
    label: str
    action: str
    left: int
    bottom: int
    width: int
    height: int

    def contains(self, x: float, y: float) -> bool:
        return (
            self.left <= x < self.left + self.width
            and self.bottom <= y < self.bottom + self.height
        )


@dataclass(frozen=True)
class _Slider:
    left: int
    bottom: int
    width: int
    height: int

    def contains(self, x: float, y: float) -> bool:
        return (
            self.left <= x <= self.left + self.width
            and self.bottom <= y <= self.bottom + self.height
        )


_PANEL_HEIGHT = 112


class Demo:
    """Orbit with drag, zoom with wheel, choose axes with buttons or keys."""

    def __init__(
        self,
        model: mujoco.MjModel,
        data: mujoco.MjData,
        triad: asTriad,
        camera: mujoco.MjvCamera,
        width: int = 1200,
        height: int = 800,
    ) -> None:
        self.model, self.data, self.triad, self.camera = model, data, triad, camera
        self.initial_distance = camera.distance
        self.initial_orthographic = camera.orthographic
        self.initial_size = triad.size
        self.perspective_fovy = float(model.vis.global_.fovy)
        self.width, self.height = width, height
        self.buttons: list[_Button] = []
        self.last_cursor = (0.0, 0.0)
        self.dragging = False
        self.slider_dragging = False
        self.slider: _Slider | None = None
        self.slider_min = min(1.0, triad.size)
        self.slider_max = max(40.0, triad.size)

    def _action(self, action: str) -> None:
        if action in "xyz" and len(action) == 1:
            self.triad.set_axis_visible(action, action not in self.triad.axes)
        elif action == "all":
            self.triad.set_axes("xyz")
        elif action == "none":
            self.triad.set_axes("")
        elif action == "labels":
            self.triad.set_labels(not self.triad.labels)
        elif action == "projection":
            self.camera.orthographic = not self.camera.orthographic
        elif action == "smaller":
            self.triad.set_size(self.triad.size / 1.2)
        elif action == "larger":
            self.triad.set_size(self.triad.size * 1.2)
        elif action == "reset":
            fresh = make_camera(self.initial_distance, self.initial_orthographic)
            for attr in ("lookat", "distance", "azimuth", "elevation", "orthographic"):
                setattr(self.camera, attr, getattr(fresh, attr))
            self.triad.set_size(self.initial_size)
            self.triad.set_axes("xyz")
            self.triad.set_labels(True)
        self.slider_min = min(self.slider_min, self.triad.size)
        self.slider_max = max(self.slider_max, self.triad.size)

    def _set_slider_pixel(self, x: float) -> None:
        if self.slider is None:
            return
        fraction = min(
            1.0, max(0.0, (x - self.slider.left) / max(1, self.slider.width))
        )
        self.triad.set_size(
            self.slider_min + fraction * (self.slider_max - self.slider_min)
        )

    def _key(self, window, key, scancode, action, mods) -> None:
        if action != glfw.PRESS:
            return
        commands = {
            glfw.KEY_X: "x",
            glfw.KEY_Y: "y",
            glfw.KEY_Z: "z",
            glfw.KEY_A: "all",
            glfw.KEY_0: "none",
            glfw.KEY_L: "labels",
            glfw.KEY_O: "projection",
            glfw.KEY_MINUS: "smaller",
            glfw.KEY_EQUAL: "larger",
            glfw.KEY_KP_ADD: "larger",
            glfw.KEY_KP_SUBTRACT: "smaller",
            glfw.KEY_R: "reset",
        }
        if key == glfw.KEY_ESCAPE:
            glfw.set_window_should_close(window, True)
        elif key in commands:
            self._action(commands[key])

    def _mouse(self, window, button, action, mods) -> None:
        if button not in (glfw.MOUSE_BUTTON_LEFT, glfw.MOUSE_BUTTON_RIGHT):
            return
        self.last_cursor = glfw.get_cursor_pos(window)
        self.dragging = False
        if action != glfw.PRESS:
            self.slider_dragging = False
            return
        ww, wh = glfw.get_window_size(window)
        fw, fh = glfw.get_framebuffer_size(window)
        x, y = self.last_cursor
        px, py = x * fw / max(ww, 1), (wh - y) * fh / max(wh, 1)
        if button == glfw.MOUSE_BUTTON_LEFT:
            if self.slider is not None and self.slider.contains(px, py):
                self.slider_dragging = True
                self._set_slider_pixel(px)
                return
            for item in self.buttons:
                if item.contains(px, py):
                    self._action(item.action)
                    return
        self.dragging = py > _PANEL_HEIGHT * fh / max(wh, 1)

    def _cursor(self, window, x, y) -> None:
        old_x, old_y = self.last_cursor
        self.last_cursor = x, y
        if self.slider_dragging:
            ww, _ = glfw.get_window_size(window)
            fw, _ = glfw.get_framebuffer_size(window)
            self._set_slider_pixel(x * fw / max(ww, 1))
            return
        if not self.dragging:
            return
        ww, wh = glfw.get_window_size(window)
        if wh <= 0:
            return
        right = glfw.get_mouse_button(window, glfw.MOUSE_BUTTON_RIGHT) == glfw.PRESS
        shift = (
            glfw.get_key(window, glfw.KEY_LEFT_SHIFT) == glfw.PRESS
            or glfw.get_key(window, glfw.KEY_RIGHT_SHIFT) == glfw.PRESS
        )
        move = (
            mujoco.mjtMouse.mjMOUSE_MOVE_H
            if right or shift
            else mujoco.mjtMouse.mjMOUSE_ROTATE_H
        )
        _move_camera(
            self.model,
            move,
            (x - old_x) / wh,
            (y - old_y) / wh,
            self.scene,
            self.camera,
        )

    def _scroll(self, window, dx, dy) -> None:
        _move_camera(
            self.model,
            mujoco.mjtMouse.mjMOUSE_ZOOM,
            0,
            0.08 * dy,
            self.scene,
            self.camera,
        )

    def _toolbar(self, width: int, height: int, *, scale: float = 1.0) -> None:
        panel = round(_PANEL_HEIGHT * scale)
        mujoco.mjr_rectangle(mujoco.MjrRect(0, 0, width, panel), 0.065, 0.08, 0.11, 1)
        self.buttons = []
        left = round(18 * scale)
        specs = [
            ("X", "x", 54),
            ("Y", "y", 54),
            ("Z", "z", 54),
            ("All", "all", 58),
            ("None", "none", 64),
            ("Labels", "labels", 88),
            ("Ortho" if self.camera.orthographic else "Persp", "projection", 88),
            ("-", "smaller", 40),
            ("+", "larger", 40),
            ("Reset", "reset", 74),
        ]
        for label, action, size in specs:
            button = _Button(
                label,
                action,
                left,
                round(64 * scale),
                round(size * scale),
                round(34 * scale),
            )
            self.buttons.append(button)
            active = (
                (action in "xyz" and len(action) == 1 and action in self.triad.axes)
                or (action == "labels" and self.triad.labels)
                or (action == "projection" and self.camera.orthographic)
            )
            color = (0.17, 0.31, 0.38) if active else (0.13, 0.16, 0.21)
            mujoco.mjr_label(
                mujoco.MjrRect(button.left, button.bottom, button.width, button.height),
                mujoco.mjtFont.mjFONT_NORMAL,
                label,
                *color,
                1,
                0.9,
                0.94,
                1,
                self.context,
            )
            left += button.width + round(6 * scale)
        mujoco.mjr_label(
            mujoco.MjrRect(
                round(18 * scale),
                round(14 * scale),
                round(230 * scale),
                round(35 * scale),
            ),
            mujoco.mjtFont.mjFONT_NORMAL,
            f"Ball diameter: {self.triad.size:.1f} mm",
            0.065,
            0.08,
            0.11,
            1,
            0.94,
            0.97,
            1,
            self.context,
        )
        self.slider = _Slider(
            round(280 * scale),
            round(12 * scale),
            max(1, width - round(321 * scale)),
            round(42 * scale),
        )
        slider = self.slider
        track_bottom = slider.bottom + round(19 * scale)
        fraction = min(
            1.0,
            max(
                0.0,
                (self.triad.size - self.slider_min)
                / (self.slider_max - self.slider_min),
            ),
        )
        knob = round(slider.left + slider.width * fraction)
        mujoco.mjr_rectangle(
            mujoco.MjrRect(
                slider.left, track_bottom, slider.width, max(1, round(6 * scale))
            ),
            0.21,
            0.26,
            0.33,
            1,
        )
        mujoco.mjr_rectangle(
            mujoco.MjrRect(
                slider.left,
                track_bottom,
                max(1, knob - slider.left),
                max(1, round(6 * scale)),
            ),
            0.22,
            0.67,
            0.83,
            1,
        )
        mujoco.mjr_label(
            mujoco.MjrRect(
                knob - round(8 * scale),
                track_bottom - round(9 * scale),
                round(16 * scale),
                round(24 * scale),
            ),
            mujoco.mjtFont.mjFONT_NORMAL,
            "",
            0.62,
            0.88,
            0.97,
            1,
            1,
            1,
            1,
            self.context,
        )

    def render_frame(self, width: int, height: int, *, ui_scale: float = 1.0) -> None:
        """Render the same scene and controls into the current framebuffer.

        The caller supplies a current OpenGL context and sets ``scene`` and
        ``context`` once. Rendering uses the configured camera and geometric
        dimensions. The media generation script uses this rendering path.
        """
        bottom = round(_PANEL_HEIGHT * ui_scale)
        viewport = mujoco.MjrRect(0, bottom, width, max(1, height - bottom))
        update_projection(self.model, self.camera, self.perspective_fovy)
        mujoco.mjv_updateScene(
            self.model,
            self.data,
            mujoco.MjvOption(),
            None,
            self.camera,
            mujoco.mjtCatBit.mjCAT_ALL,
            self.scene,
        )
        self.triad.append_to_scene(self.scene, data=self.data)
        mujoco.mjr_render(viewport, self.scene, self.context)
        self.triad.draw_labels(self.scene, viewport, self.context)
        self._toolbar(width, height, scale=ui_scale)

    def read_pixels(self, width: int, height: int) -> np.ndarray:
        """Read the current framebuffer as top-down RGB pixels."""
        pixels = np.empty((height, width, 3), dtype=np.uint8)
        mujoco.mjr_readPixels(
            pixels, None, mujoco.MjrRect(0, 0, width, height), self.context
        )
        return np.flipud(pixels)

    def run(self, *, max_frames: int | None = None, capture: str | None = None) -> None:
        if not glfw.init():
            raise RuntimeError(
                "GLFW could not initialize; a desktop display is required"
            )
        window = None
        try:
            glfw.window_hint(glfw.SAMPLES, 4)
            window = glfw.create_window(
                max(820, self.width),
                max(300, self.height),
                "asTriad | MuJoCo",
                None,
                None,
            )
            if not window:
                raise RuntimeError("Could not create the MuJoCo viewer window")
            glfw.set_window_size_limits(
                window, 820, 300, glfw.DONT_CARE, glfw.DONT_CARE
            )
            glfw.make_context_current(window)
            glfw.swap_interval(1)
            self.scene = mujoco.MjvScene(
                self.model,
                maxgeom=max(
                    1000,
                    self.model.ngeom + self.model.nsite + self.triad.geom_count + 128,
                ),
            )
            _, logical_height = glfw.get_window_size(window)
            _, framebuffer_height = glfw.get_framebuffer_size(window)
            font_scale = min(
                300,
                max(100, round(3 * framebuffer_height / max(1, logical_height)) * 50),
            )
            self.context = mujoco.MjrContext(self.model, font_scale)
            glfw.set_key_callback(window, self._key)
            glfw.set_mouse_button_callback(window, self._mouse)
            glfw.set_cursor_pos_callback(window, self._cursor)
            glfw.set_scroll_callback(window, self._scroll)
            frame = 0
            while not glfw.window_should_close(window):
                width, height = glfw.get_framebuffer_size(window)
                if width == 0 or height == 0:
                    glfw.wait_events_timeout(0.05)
                    continue
                _, logical_height = glfw.get_window_size(window)
                self.render_frame(
                    width, height, ui_scale=height / max(logical_height, 1)
                )
                frame += 1
                if capture and (max_frames is None or frame >= max_frames):
                    write_png(capture, self.read_pixels(width, height))
                    capture = None
                glfw.swap_buffers(window)
                glfw.poll_events()
                if max_frames is not None and frame >= max_frames:
                    break
        finally:
            if hasattr(self, "context"):
                self.context.free()
            if window:
                glfw.destroy_window(window)
            glfw.terminate()
