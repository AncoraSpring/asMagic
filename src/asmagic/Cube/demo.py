"""Native MuJoCo viewer with editable cube dimensions and STL export."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from pathlib import Path
import threading
import time

import glfw
import mujoco
import numpy as np
from PIL import Image
from ..Triad import AsTriad

from .core import AsCube
from .geometry import CubeSpec
from .widget import ViewCube
from .markers import MarkerLayout, marker_geom_ids, marker_metadata, set_marker_visibility


DEFAULT_XML = '''<mujoco model="asCube navigation">
  <statistic center=".025 .025 .025" extent=".2"/>
  <visual>
    <global offwidth="1920" offheight="1200"/>
    <quality offsamples="4"/>
    <headlight ambient=".5 .5 .5" diffuse=".65 .65 .65"/>
    <rgba haze=".12 .14 .18 1"/>
  </visual>
  <worldbody/>
</mujoco>'''


def make_camera(size: float = 40) -> mujoco.MjvCamera:
    """Frame the origin triad; cube dimensions do not change this framing."""
    camera = mujoco.MjvCamera()
    mujoco.mjv_defaultCamera(camera)
    camera.azimuth, camera.elevation = 135, -25
    camera.lookat[:] = (.025, .025, .025)
    camera.distance = .42
    return camera


def update_projection(model, camera, fovy=45):
    model.vis.global_.orthographic = camera.orthographic
    model.vis.global_.fovy = (2 * camera.distance * math.tan(math.radians(fovy) / 2)
                              if camera.orthographic else fovy)


def move_camera(model, action, dx, dy, scene, camera):
    # MuJoCo 3.17 removed the scene argument.
    try:
        mujoco.mjv_moveCamera(model, action, dx, dy, camera)
    except TypeError:
        mujoco.mjv_moveCamera(model, action, dx, dy, scene, camera)


@dataclass
class Button:
    action: str
    rect: mujoco.MjrRect

    def contains(self, x, y):
        return (self.rect.left <= x < self.rect.left + self.rect.width
                and self.rect.bottom <= y < self.rect.bottom + self.rect.height)


class Viewer:
    """Cube editor plus a navigation widget, using public MuJoCo/GLFW APIs."""

    fields = (("size", "Face distance / mm"),)
    advanced_fields = (("flat_diameter", "Corner flat / mm"),
                       ("insert_diameter", "Insert OD / mm"),
                       ("insert_depth", "Insert depth / mm"))

    def __init__(self, spec: CubeSpec | None = None, *, model_path=None, model=None, data=None,
                 output: str | Path = "exports/asCube.stl", width=1200, height=800,
                 marker_layout=None, show_markers=None):
        self.spec = spec or CubeSpec()
        if not isinstance(self.spec, CubeSpec):
            raise TypeError("spec must be a CubeSpec")
        if model_path is not None and (model is not None or data is not None):
            raise ValueError("pass either model_path or model/data")
        if model is not None and not isinstance(model, mujoco.MjModel):
            raise TypeError("model must be a MuJoCo MjModel")
        if data is not None and (not isinstance(data, mujoco.MjData) or data.model is not model):
            raise ValueError("data must belong to the supplied model")
        self.model_path = model_path
        self._host_scene = model_path is not None or model is not None
        self.output = Path(output)
        self.width, self.height = width, height
        self.viewport = mujoco.MjrRect(0, 0, max(1, width), max(1, height))
        self.camera = make_camera(self.spec.size)
        self.buttons = []
        self.advanced_open = False
        self.editing = None
        self.edit_text = ""
        self.select_all = False
        self.dragging = False
        self.last_cursor = (0, 0)
        self.status = ""
        self.context = None
        self.widget = None
        self.window = None
        self._closed = False
        self.paused = False
        self.model = (model if model is not None else
                      mujoco.MjModel.from_xml_path(str(Path(model_path).resolve()))
                      if model_path is not None else mujoco.MjModel.from_xml_string(DEFAULT_XML))
        self.data = data if data is not None else mujoco.MjData(self.model)
        metadata = marker_metadata(self.model)
        if marker_layout is None and metadata is not None:
            marker_layout = MarkerLayout.from_dict(metadata["layout"])
            if spec is None:
                self.spec = CubeSpec(**metadata["layout"]["cube_spec"])
        elif marker_layout is not None and spec is None:
            self.spec = MarkerLayout.load(marker_layout).cube_spec()
        self.marker_layout = None if marker_layout is None else MarkerLayout.load(marker_layout)
        self.show_markers = (bool(np.any(self.model.geom_rgba[marker_geom_ids(self.model), 3] > 0))
                             if metadata is not None else self.marker_layout is not None) if show_markers is None else show_markers
        if not isinstance(self.show_markers, bool):
            raise TypeError("show_markers must be True or False")
        self._marker_ids = marker_geom_ids(self.model)
        self._initial_marker_alpha = self.model.geom_rgba[self._marker_ids, 3].copy()
        # Borrowed simulation data is used verbatim. The caller controls forward
        # kinematics and stepping, exactly as in its existing simulation loop.
        if data is None:
            mujoco.mj_forward(self.model, self.data)
        visual = self.model.vis.global_
        self._initial_visual = (visual.fovy, visual.orthographic, visual.offwidth, visual.offheight)
        self.host_fovy = 45 if visual.orthographic else float(visual.fovy)
        if self._host_scene:
            mujoco.mjv_defaultFreeCamera(self.model, self.camera)
            self.camera.orthographic = bool(visual.orthographic)
            if visual.orthographic:
                self.camera.distance = visual.fovy / (2 * math.tan(math.radians(45) / 2))
        self.triad = AsTriad(size=20, name="world", position=(0, 0, 0))
        # asTriad owns its shaft/head primitives and their capacity requirement.
        # Reserve its public count instead of assuming one geom per arrow.
        self.scene = mujoco.MjvScene(
            self.model, maxgeom=max(1000, self.model.ngeom + self.triad.geom_count)
        )
        self._load()

    def _load(self):
        """Replace only the navigation/print cube, preserving the main scene."""
        cube = AsCube(spec=self.spec, marker_layout=self.marker_layout, show_markers=self.show_markers)
        widget = ViewCube(self.spec, mesh=cube.mesh, marker_layout=self.marker_layout, show_markers=self.show_markers)
        if self.widget:
            self.widget.close()
        self.cube, self.widget = cube, widget
        set_marker_visibility(self.model, self.show_markers)

    def set_markers(self, visible):
        original = self.show_markers
        try:
            if not isinstance(visible, bool):
                raise TypeError("show_markers must be True or False")
            self.show_markers = visible
            self._load()
            self.status = ""
            return True
        except (TypeError, ValueError, RuntimeError) as error:
            self.show_markers = original
            self.status = str(error)
            return False

    def select_profile(self, name):
        original = self.spec, self.marker_layout, self.show_markers
        try:
            if name not in ("blade34", "m6"):
                raise ValueError("profile must be blade34 or m6")
            self.marker_layout = MarkerLayout.load("blade34") if name == "blade34" else None
            self.spec = self.marker_layout.cube_spec() if self.marker_layout else CubeSpec()
            self.show_markers = self.marker_layout is not None
            self._load()
            self.status = ""
            return True
        except (TypeError, ValueError, RuntimeError) as error:
            self.spec, self.marker_layout, self.show_markers = original
            self.status = str(error)
            return False

    def change(self, **updates):
        original = self.spec
        try:
            candidate = replace(self.spec, **updates)
            self.spec = candidate
            self._load()
            if not candidate.corner_cuts and self.editing in dict(self.advanced_fields):
                self.editing = None
            self.status = ""
            return True
        except (ValueError, RuntimeError, TypeError) as error:
            self.spec = original
            self.status = str(error)
            return False

    def action(self, name):
        if name.startswith("field:"):
            field = name[6:]
            if field not in dict(self.fields + self.advanced_fields):
                return
            if field in dict(self.advanced_fields) and not self.spec.corner_cuts:
                return
            self.editing = field
            self.edit_text = f"{getattr(self.spec, self.editing):g}"
            self.select_all = True
        elif name == "advanced":
            self.advanced_open = not self.advanced_open
            if not self.advanced_open and self.editing in dict(self.advanced_fields):
                self.editing = None
        elif name == "corner_cuts":
            updates = {"corner_cuts": not self.spec.corner_cuts}
            if self.spec.corner_cuts:
                updates["through_pairs"] = ()
            self.change(**updates)
        elif name == "profile":
            self.select_profile("blade34" if self.marker_layout is None else "m6")
        elif name == "markers":
            self.set_markers(not self.show_markers)
        elif name.startswith("pair:"):
            pair = int(name[5:])
            selected = set(self.spec.through_pairs)
            selected.symmetric_difference_update({pair})
            self.change(through_pairs=tuple(sorted(selected)))
        elif name == "all":
            self.change(through_pairs=(0, 1, 2, 3))
        elif name == "blind":
            self.change(through_pairs=())
        elif name in ("flat6", "flat8"):
            self.change(flat_diameter=float(name[4:]))
        elif name == "projection":
            self.camera.orthographic = not self.camera.orthographic
        elif name == "home":
            fresh = make_camera(self.spec.size)
            if self._host_scene:
                mujoco.mjv_defaultFreeCamera(self.model, fresh)
            for attr in ("azimuth", "elevation", "distance", "lookat"):
                setattr(self.camera, attr, getattr(fresh, attr))
        elif name == "export":
            try:
                self.cube.export_stl(self.output)
                self.status = f"Saved {self.output.name}"
                print(f"Saved {self.output.resolve()}", flush=True)
            except (ValueError, OSError, RuntimeError) as error:
                self.status = str(error)

    def commit_edit(self):
        if self.editing is None:
            return
        try:
            value = float(self.edit_text)
        except ValueError:
            self.status = "Enter a valid number"
            return
        if self.change(**{self.editing: value}):
            self.editing = None

    def _key(self, window, key, scancode, action, mods):
        if action not in (glfw.PRESS, glfw.REPEAT):
            return
        if self.editing is not None:
            if key in (glfw.KEY_ENTER, glfw.KEY_KP_ENTER):
                self.commit_edit()
            elif key == glfw.KEY_ESCAPE:
                self.editing = None
            elif key == glfw.KEY_BACKSPACE:
                self.edit_text = "" if self.select_all else self.edit_text[:-1]
                self.select_all = False
            elif key == glfw.KEY_A and mods & (glfw.MOD_CONTROL | glfw.MOD_SUPER):
                self.select_all = True
            return
        if key == glfw.KEY_ESCAPE:
            glfw.set_window_should_close(window, True)
        elif key == glfw.KEY_E:
            self.action("export")
        elif key == glfw.KEY_O:
            self.action("projection")
        elif key == glfw.KEY_R:
            self.action("home")
        elif key == glfw.KEY_SPACE:
            self.paused = not self.paused

    def _char(self, window, codepoint):
        if self.editing and chr(codepoint) in "0123456789.eE+-":
            self.edit_text = ("" if self.select_all else self.edit_text) + chr(codepoint)
            self.select_all = False

    @staticmethod
    def framebuffer_point(window, x, y):
        ww, wh = glfw.get_window_size(window)
        fw, fh = glfw.get_framebuffer_size(window)
        return x * fw / max(ww, 1), (wh - y) * fh / max(wh, 1)

    def _mouse(self, window, button, action, mods):
        if button not in (glfw.MOUSE_BUTTON_LEFT, glfw.MOUSE_BUTTON_RIGHT):
            return
        self.last_cursor = glfw.get_cursor_pos(window)
        x, y = self.framebuffer_point(window, *self.last_cursor)
        if action == glfw.RELEASE:
            if button == glfw.MOUSE_BUTTON_LEFT:
                self.widget.pointer_up(x, y, self.camera, self.viewport)
            self.dragging = False
            return
        if button == glfw.MOUSE_BUTTON_LEFT:
            for item in self.buttons:
                if item.contains(x, y):
                    if self.editing and item.action != f"field:{self.editing}":
                        self.commit_edit()
                        if self.editing:
                            return
                    self.action(item.action)
                    return
            if self.widget.pointer_down(x, y, self.camera, self.viewport):
                return
        if hasattr(self, "panel") and self.panel.contains(x, y):
            return
        self.dragging = x >= self.viewport.left and y >= self.viewport.bottom

    def _cursor(self, window, x, y):
        old_x, old_y = self.last_cursor
        self.last_cursor = x, y
        px, py = self.framebuffer_point(window, x, y)
        if self.widget.pointer_move(px, py, self.camera, self.viewport):
            return
        if not self.dragging:
            return
        _, height = glfw.get_window_size(window)
        right = glfw.get_mouse_button(window, glfw.MOUSE_BUTTON_RIGHT) == glfw.PRESS
        shift = glfw.get_key(window, glfw.KEY_LEFT_SHIFT) == glfw.PRESS
        mode = mujoco.mjtMouse.mjMOUSE_MOVE_H if right or shift else mujoco.mjtMouse.mjMOUSE_ROTATE_H
        move_camera(self.model, mode, (x - old_x) / max(1, height),
                    (y - old_y) / max(1, height), self.scene, self.camera)

    def _scroll(self, window, dx, dy):
        move_camera(self.model, mujoco.mjtMouse.mjMOUSE_ZOOM, 0, .08 * dy,
                    self.scene, self.camera)

    def _panel(self, width, height, scale):
        import textwrap

        self.buttons = []
        lines = textwrap.wrap(self.status, width=28)[:3]
        field_height = 64
        base_top = 62
        advanced_top = base_top + field_height * len(self.fields)
        export_top = advanced_top + 42
        if self.advanced_open:
            export_top += 234 if self.marker_layout is not None else 84 + field_height * len(self.advanced_fields)
        status_top = export_top + 48
        card_height = export_top + 34 + (14 + 28 * len(lines) if lines else 0)
        rect = mujoco.MjrRect(round(16 * scale), height - round((16 + card_height) * scale),
                             round(248 * scale), round(card_height * scale))
        self.panel = Button("", rect)
        mujoco.mjr_rectangle(rect, .10, .12, .15, 1)

        def label(text, top, height_=26, action=None, active=False, enabled=True):
            rect = mujoco.MjrRect(round(30 * scale), height - round((top + height_) * scale),
                                 round(220 * scale), max(round(height_ * scale), self.context.charHeight))
            bg = ((.13, .15, .18) if not enabled else (.19, .34, .40) if active
                  else (.17, .20, .24) if action else (.10, .12, .15))
            color = (.9, .93, .96) if enabled else (.45, .49, .54)
            mujoco.mjr_label(rect, mujoco.mjtFont.mjFONT_NORMAL, text,
                             *bg, 1, *color, self.context)
            if action and enabled:
                self.buttons.append(Button(action, rect))

        def field_row(key, title, top, *, enabled=True):
            label(title, top, 20, enabled=enabled)
            value = self.edit_text + "_" if self.editing == key else f"{getattr(self.spec, key):g}"
            label(value, top + 24, 30, f"field:{key}", self.editing == key, enabled)

        label("asCube", 24, 30)
        for i, (key, title) in enumerate(self.fields):
            field_row(key, title, base_top + field_height * i)
        label("Advanced  -" if self.advanced_open else "Advanced  +",
              advanced_top, 30, "advanced")
        if self.advanced_open:
            label("Profile: Blade markers" if self.marker_layout else "Profile: M6 cube",
                  advanced_top + 42, 30, "profile")
            if self.marker_layout is not None:
                label(f"ArUco markers: {'On' if self.show_markers else 'Off'}", advanced_top + 84, 30,
                      "markers", self.show_markers)
                label(self.marker_layout.dictionary.removeprefix("DICT_"), advanced_top + 126, 22)
                label(f"Patch / mm: {self.marker_layout.dimensions_mm(self.spec)[0]:g}", advanced_top + 150, 22)
                label(f"Pattern / mm: {self.marker_layout.dimensions_mm(self.spec)[1]:.3f}", advanced_top + 174, 22)
                label(f"Fillet / mm: {self.spec.edge_radius:g}", advanced_top + 198, 22)
            else:
                label(f"Corner cuts: {'On' if self.spec.corner_cuts else 'Off'}",
                      advanced_top + 84, 30, "corner_cuts", self.spec.corner_cuts)
                for i, (key, title) in enumerate(self.advanced_fields):
                    field_row(key, title, advanced_top + 126 + field_height * i,
                              enabled=self.spec.corner_cuts)
        label("Export STL", export_top, 34, "export", True)
        for i, line in enumerate(lines):
            label(line, status_top + i * 28, 26)

    def render(self, width, height, scale=1):
        self.viewport = mujoco.MjrRect(0, 0, max(1, width), max(1, height))
        update_projection(self.model, self.camera, getattr(self, "host_fovy", 45))
        mujoco.mjv_updateScene(self.model, self.data, mujoco.MjvOption(), None,
                               self.camera, mujoco.mjtCatBit.mjCAT_ALL, self.scene)
        if not self._host_scene:
            self.triad.append_to_scene(self.scene)
        mujoco.mjr_render(self.viewport, self.scene, self.context)
        if not self._host_scene:
            self.triad.draw_labels(self.scene, self.viewport, self.context)
        self._panel(width, height, scale)
        self.widget.pixel_size = round(256 * scale)
        self.widget.margin = round(16 * scale)
        self.widget.render(self.camera, self.viewport, self.context)

    def screenshot(self, path, width=None, height=None):
        """Render one offscreen image and release this viewer's resources."""
        if self.window is not None or self._closed:
            raise RuntimeError("screenshot requires a fresh viewer with no open window")
        width, height = width or self.width, height or self.height
        self.model.vis.global_.offwidth = max(width, self.model.vis.global_.offwidth)
        self.model.vis.global_.offheight = max(height, self.model.vis.global_.offheight)
        gl = mujoco.GLContext(width, height)
        gl.make_current()
        try:
            self.font_scale = 150
            self.context = mujoco.MjrContext(self.model, self.font_scale)
            mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, self.context)
            self.render(width, height)
            pixels = np.empty((height, width, 3), dtype=np.uint8)
            mujoco.mjr_readPixels(pixels, None, mujoco.MjrRect(0, 0, width, height), self.context)
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(np.flipud(pixels)).save(target)
        finally:
            self.close()
            gl.free()

    def open(self):
        """Open the native window without stepping or resetting simulation data."""
        if self._closed:
            raise RuntimeError("this viewer is closed; create a new Viewer")
        if self.window is not None:
            return self
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("asCube's native viewer must run on the main thread")
        if not glfw.init():
            raise RuntimeError("GLFW could not initialize; a desktop display is required")
        try:
            glfw.window_hint(glfw.SAMPLES, 4)
            self.window = glfw.create_window(self.width, self.height, "asCube | MuJoCo", None, None)
            if not self.window:
                raise RuntimeError("Could not create the MuJoCo window")
            glfw.set_window_size_limits(self.window, 720, 600, glfw.DONT_CARE, glfw.DONT_CARE)
            glfw.make_context_current(self.window)
            glfw.swap_interval(1)
            _, wh = glfw.get_window_size(self.window)
            _, fh = glfw.get_framebuffer_size(self.window)
            self.font_scale = min(300, max(100, round(3 * fh / max(wh, 1)) * 50))
            self.context = mujoco.MjrContext(self.model, self.font_scale)
            glfw.set_key_callback(self.window, self._key)
            glfw.set_char_callback(self.window, self._char)
            glfw.set_mouse_button_callback(self.window, self._mouse)
            glfw.set_cursor_pos_callback(self.window, self._cursor)
            glfw.set_scroll_callback(self.window, self._scroll)
            return self
        except BaseException:
            self.close()
            raise

    def is_running(self):
        """Whether this viewer has an open window that has not been closed."""
        return (self.window is not None and not self._closed
                and not glfw.window_should_close(self.window))

    def sync(self, *, capture=None):
        """Draw current simulation data and process input; perform no physics."""
        if not self.is_running():
            return False
        glfw.make_context_current(self.window)
        width, height = glfw.get_framebuffer_size(self.window)
        if width == 0 or height == 0:
            glfw.wait_events_timeout(.05)
            return self.is_running()
        _, logical_height = glfw.get_window_size(self.window)
        self.render(width, height, height / max(logical_height, 1))
        if capture is not None:
            pixels = np.empty((height, width, 3), dtype=np.uint8)
            mujoco.mjr_readPixels(pixels, None, mujoco.MjrRect(0, 0, width, height), self.context)
            target = Path(capture)
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(np.flipud(pixels)).save(target)
        glfw.swap_buffers(self.window)
        glfw.poll_events()
        return self.is_running()

    def close(self):
        """Release this viewer's window/GPU resources and restore visual settings."""
        if self._closed:
            return
        if self.window is not None:
            glfw.make_context_current(self.window)
        self.widget.close()
        if self.context is not None:
            self.context.free()
            self.context = None
        if self.window is not None:
            glfw.destroy_window(self.window)
            self.window = None
        # Do not globally terminate GLFW: callers may own other GLFW windows.
        visual = self.model.vis.global_
        visual.fovy, visual.orthographic, visual.offwidth, visual.offheight = self._initial_visual
        self.model.geom_rgba[self._marker_ids, 3] = self._initial_marker_alpha
        self._closed = True

    def run(self, *, max_frames=None, capture=None, auto_step=True):
        """Run a convenience window, optionally advancing a loaded simulation."""
        if max_frames is not None and (isinstance(max_frames, bool) or not isinstance(max_frames, int) or max_frames < 1):
            raise ValueError("max_frames must be a positive integer")
        self.open()
        try:
            frame = 0
            previous = time.monotonic()
            accumulator = 0.0
            while self.is_running():
                now = time.monotonic()
                if auto_step and self._host_scene and not self.paused:
                    accumulator = min(.25, accumulator + max(0, now - previous))
                    timestep = float(self.model.opt.timestep)
                    while accumulator >= timestep:
                        mujoco.mj_step(self.model, self.data)
                        accumulator -= timestep
                else:
                    accumulator = 0.0
                previous = now
                target = capture if (capture is not None and (max_frames is None or frame + 1 >= max_frames)) else None
                self.sync(capture=target)
                if target is not None:
                    capture = None
                frame += 1
                if max_frames is not None and frame >= max_frames:
                    break
        finally:
            self.close()
