"""A screen-fixed MuJoCo view cube, backed by the printable cube mesh.

Render this after the host scene, passing the host ``MjrContext``. Pointer
coordinates are framebuffer pixels with the origin at the bottom left. The
widget renders into its own framebuffer then composites into the host target;
this works for both window rendering and offscreen screenshots. No host model,
simulation data, look-at point or zoom is changed by the widget.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import xml.etree.ElementTree as ET
from numbers import Integral

import mujoco
import numpy as np

from .geometry import CubeSpec, build_mesh
from .markers import MarkerLayout, append_markers


_FACE_LABELS = (
    ("RIGHT", (1, 0, 0)), ("LEFT", (-1, 0, 0)),
    ("BACK", (0, 1, 0)), ("FRONT", (0, -1, 0)),
    ("TOP", (0, 0, 1)), ("BOTTOM", (0, 0, -1)),
)


def camera_direction(camera: mujoco.MjvCamera) -> np.ndarray:
    """Unit vector from the look-at point toward MuJoCo's free camera."""
    azimuth, elevation = np.radians([camera.azimuth, camera.elevation])
    return np.array([-math.cos(azimuth) * math.cos(elevation),
                     -math.sin(azimuth) * math.cos(elevation),
                     -math.sin(elevation)])


def _basis(camera: mujoco.MjvCamera) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    azimuth, elevation = np.radians([camera.azimuth, camera.elevation])
    right = np.array([math.sin(azimuth), -math.cos(azimuth), 0.0])
    up = np.array([-math.cos(azimuth) * math.sin(elevation),
                   -math.sin(azimuth) * math.sin(elevation), math.cos(elevation)])
    return camera_direction(camera), right, up


def snap(camera: mujoco.MjvCamera, direction) -> None:
    """Look toward the origin from ``direction``, retaining host pan and zoom.

    The direction can be a face normal, edge diagonal or corner diagonal.
    Top/bottom views retain the current azimuth so they have a stable up axis.
    """
    value = np.asarray(direction, dtype=float)
    if value.shape != (3,) or not np.all(np.isfinite(value)) or np.linalg.norm(value) < 1e-12:
        raise ValueError("direction must be a finite, nonzero three-vector")
    value = value / np.linalg.norm(value)
    camera.type = mujoco.mjtCamera.mjCAMERA_FREE
    if math.hypot(value[0], value[1]) > 1e-10:
        camera.azimuth = math.degrees(math.atan2(-value[1], -value[0])) % 360
    camera.elevation = -math.degrees(math.asin(float(np.clip(value[2], -1, 1))))


@dataclass
class _Pointer:
    x: float
    y: float
    azimuth: float
    elevation: float
    dragged: bool = False


class ViewCube:
    """An interactive rounded orientation cube in the upper right corner.

    ``ViewCube(size=40)`` uses millimeter dimensions; ``spec`` supplies a
    complete specification instead. Both use the same mesh as STL export.
    ``pixel_size`` and
    ``margin`` control only the screen layout and are framebuffer pixels. The
    host owns event dispatch and the OpenGL context. ``close`` must be called
    before that OpenGL context is destroyed.

    Picking intentionally uses the rounded outer envelope: a click in a screw
    opening still selects its corner, instead of falling through the hole.
    """

    def __init__(self, spec: CubeSpec | None = None, pixel_size: int = 190,
                 margin: int = 16, *, size: float | None = None, mesh=None,
                 marker_layout=None, show_markers=False) -> None:
        if isinstance(pixel_size, bool) or not isinstance(pixel_size, Integral) or pixel_size < 48:
            raise ValueError("pixel_size must be an integer of at least 48")
        if isinstance(margin, bool) or not isinstance(margin, Integral) or margin < 0:
            raise ValueError("margin must be a nonnegative integer")
        if spec is not None and not isinstance(spec, CubeSpec):
            raise TypeError("spec must be a CubeSpec")
        if spec is not None and size is not None:
            raise ValueError("pass either spec or size")
        self.spec = CubeSpec(size=40 if size is None else size) if spec is None else spec
        self.marker_layout = None if marker_layout is None else MarkerLayout.load(marker_layout)
        if not isinstance(show_markers, bool):
            raise TypeError("show_markers must be True or False")
        self.show_markers = show_markers
        self.pixel_size = int(pixel_size)
        self.margin = int(margin)
        self._span = float(self.spec.size) * .002
        self._pointer: _Pointer | None = None
        self._context: mujoco.MjrContext | None = None
        self._font_scale: int | None = None
        self._pixels: np.ndarray | None = None
        self._host_pixels: np.ndarray | None = None
        self._depth: np.ndarray | None = None
        self._closed = False
        self.mesh = build_mesh(self.spec) if mesh is None else mesh
        # MuJoCo uses the original triangles for rendering, including concave
        # insert seats and channels. Its collision hull is never used here.
        xml = f'''<mujoco model="asCube view cube">
          <compiler angle="radian"/>
          <visual>
            <global offwidth="{self.pixel_size}" offheight="{self.pixel_size}"
                    orthographic="true" fovy="{self._span}"/>
            <quality offsamples="4" shadowsize="1024"/>
            <headlight ambient="0.55 0.55 0.55" diffuse="0.45 0.45 0.45"
                       specular="0 0 0"/>
            <rgba haze="0.065 0.080 0.105 1"/>
            <map znear="0.001" zfar="20"/>
          </visual>
          <asset><mesh name="cube" file="cube.stl" scale=".001 .001 .001"/>
            <material name="matte_gray" rgba="0.72 0.75 0.78 1"
                      specular="0.02" shininess="0.08"/>
          </asset>
          <worldbody>
            <geom type="mesh" mesh="cube" material="matte_gray" contype="0" conaffinity="0"/>
          </worldbody>
        </mujoco>'''
        if self.marker_layout is not None:
            root = ET.fromstring(xml)
            append_markers(root, self.spec, self.marker_layout, self.show_markers)
            root.find("visual/map").set("znear", "0.05")
            xml = ET.tostring(root, encoding="unicode")
        self.model = mujoco.MjModel.from_xml_string(xml, {"cube.stl": self.mesh.export(file_type="stl")})
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        self.scene = mujoco.MjvScene(self.model, maxgeom=self.model.ngeom)
        self.option = mujoco.MjvOption()
        self.camera = mujoco.MjvCamera()
        mujoco.mjv_defaultCamera(self.camera)
        self.camera.type = mujoco.mjtCamera.mjCAMERA_FREE
        self.camera.lookat[:] = 0
        self.camera.distance = float(self.spec.size) * .003
        self.camera.orthographic = True

    def rect(self, viewport: mujoco.MjrRect) -> mujoco.MjrRect:
        """Current upper-right square, clipped to the supplied host viewport."""
        width, height = max(1, int(viewport.width)), max(1, int(viewport.height))
        margin = min(self.margin, max(0, (min(width, height) - 1) // 2))
        size = max(1, min(self.pixel_size, width - 2 * margin, height - 2 * margin))
        return mujoco.MjrRect(viewport.left + width - margin - size,
                             viewport.bottom + height - margin - size, size, size)

    def contains(self, x: float, y: float, viewport: mujoco.MjrRect) -> bool:
        box = self.rect(viewport)
        return box.left <= x < box.left + box.width and box.bottom <= y < box.bottom + box.height

    def project(self, point, camera: mujoco.MjvCamera, viewport: mujoco.MjrRect) -> tuple[float, float]:
        """Project a cube-local point in millimeters into framebuffer pixels."""
        _, right, up = _basis(camera)
        point = np.asarray(point, dtype=float) * .001
        box = self.rect(viewport)
        return (box.left + box.width * (.5 + np.dot(point, right) / self._span),
                box.bottom + box.height * (.5 + np.dot(point, up) / self._span))

    def _radius(self) -> float:
        # Geometry owns this parameter; keep the fallback for early 0.1 specs.
        return float(getattr(self.spec, "edge_radius",
                             max(float(self.spec.size) * .18,
                                 float(self.spec.flat_diameter) * math.sqrt(3) * .53)))

    def hit_test(self, x: float, y: float, viewport: mujoco.MjrRect,
                 camera: mujoco.MjvCamera) -> np.ndarray | None:
        """Return a face/edge/corner view direction for a logical envelope hit."""
        if not self.contains(x, y, viewport):
            return None
        box = self.rect(viewport)
        toward_eye, right, up = _basis(camera)
        size = float(self.spec.size)
        span = self._span * 1000
        origin = (toward_eye * size * 3
                  + right * ((x - box.left) / box.width - .5) * span
                  + up * ((y - box.bottom) / box.height - .5) * span)
        ray = -toward_eye
        radius, half = self._radius(), size / 2
        inner = half - radius
        flat_offset = self.spec.corner_offset
        normals = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) / math.sqrt(3)
        distance = 0.0
        point = origin
        for _ in range(100):
            point = origin + ray * distance
            q = np.abs(point) - inner
            rounded = float(np.linalg.norm(np.maximum(q, 0)) + min(float(np.max(q)), 0) - radius)
            step = rounded
            if self.spec.corner_cuts:
                cut = float(np.max(normals @ point) - flat_offset)
                step = max(step, cut)
            if step < size * 1e-6:
                active = np.abs(point) > inner + size * 1e-5
                if not np.any(active):
                    active[np.argmax(np.abs(point))] = True
                direction = np.sign(point) * active
                return direction / np.linalg.norm(direction)
            distance += max(step, size * 1e-7)
            if distance > size * 7:
                return None
        return None

    def pointer_down(self, x: float, y: float, camera: mujoco.MjvCamera,
                     viewport: mujoco.MjrRect) -> bool:
        if not self.contains(x, y, viewport):
            return False
        self._pointer = _Pointer(x, y, float(camera.azimuth), float(camera.elevation))
        return True

    def pointer_move(self, x: float, y: float, camera: mujoco.MjvCamera,
                     viewport: mujoco.MjrRect) -> bool:
        if self._pointer is None:
            return False
        pointer = self._pointer
        dx, dy = x - pointer.x, y - pointer.y
        pointer.dragged = pointer.dragged or math.hypot(dx, dy) > 4
        if pointer.dragged:
            scale = 180 / self.rect(viewport).width
            camera.type = mujoco.mjtCamera.mjCAMERA_FREE
            camera.azimuth = (pointer.azimuth - dx * scale) % 360
            # Input Y increases upward. Raising MuJoCo's elevation moves the
            # visible near face upward, matching the cube being grabbed.
            camera.elevation = float(np.clip(pointer.elevation + dy * scale, -89.9, 89.9))
        return True

    def pointer_up(self, x: float, y: float, camera: mujoco.MjvCamera,
                   viewport: mujoco.MjrRect) -> bool:
        if self._pointer is None:
            return False
        self.pointer_move(x, y, camera, viewport)
        pointer, self._pointer = self._pointer, None
        if not pointer.dragged:
            direction = self.hit_test(x, y, viewport, camera)
            if direction is not None:
                snap(camera, direction)
        return True

    def reset(self, camera: mujoco.MjvCamera) -> None:
        """Return to a front/right/top isometric view without changing framing."""
        snap(camera, (1, -1, 1))

    def _draw_labels(self, box: mujoco.MjrRect) -> None:
        eye, right, up = _basis(self.camera)
        for label, normal in _FACE_LABELS:
            normal = np.asarray(normal, dtype=float)
            if np.dot(normal, eye) <= .22:
                continue
            point = normal * float(self.spec.size) * .00051
            x = box.width * (.5 + np.dot(point, right) / self._span)
            y = box.height * (.5 + np.dot(point, up) / self._span)
            # Small default MuJoCo font: readable without covering corner flats.
            width = sum(int(self._context.charWidth[ord(char)]) for char in label) + 4
            height = int(self._context.charHeight) + 4
            label_rect = mujoco.MjrRect(round(x - width / 2), round(y - height / 2), width, height)
            mujoco.mjr_label(label_rect, mujoco.mjtFont.mjFONT_NORMAL, label,
                             0, 0, 0, 0, .12, .16, .22, self._context)

    def render(self, camera: mujoco.MjvCamera, viewport: mujoco.MjrRect,
               context: mujoco.MjrContext) -> None:
        """Draw over the host's current target after its main scene render."""
        if self._closed:
            raise RuntimeError("ViewCube has been closed")
        if viewport.width <= 0 or viewport.height <= 0:
            return
        box = self.rect(viewport)
        font_scale = max(50, min(300, round(box.width / 256 * 2) * 50))
        if self._context is None:
            self._context = mujoco.MjrContext(self.model, font_scale)
            self._font_scale = font_scale
        elif self._font_scale != font_scale:
            mujoco.mjr_changeFont(font_scale, self._context)
            self._font_scale = font_scale
        if self._context.offWidth != box.width or self._context.offHeight != box.height:
            mujoco.mjr_resizeOffscreen(box.width, box.height, self._context)
        if self._pixels is None or self._pixels.shape != (box.height, box.width, 3):
            self._pixels = np.empty((box.height, box.width, 3), dtype=np.uint8)
            self._host_pixels = np.empty_like(self._pixels)
            self._depth = np.empty((box.height, box.width), dtype=np.float32)
        # Preserve the host behind the cube, so the inset has no opaque square
        # background. Native mjr_drawPixels accepts RGB rather than RGBA.
        target = context.currentBuffer
        mujoco.mjr_setBuffer(target, context)
        mujoco.mjr_readPixels(self._host_pixels, None, box, context)
        self.camera.azimuth = camera.azimuth
        self.camera.elevation = camera.elevation
        self.model.vis.global_.orthographic = 1
        self.model.vis.global_.fovy = self._span
        mujoco.mjv_updateScene(self.model, self.data, self.option, None, self.camera,
                               mujoco.mjtCatBit.mjCAT_ALL, self.scene)
        local = mujoco.MjrRect(0, 0, box.width, box.height)
        try:
            mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, self._context)
            mujoco.mjr_render(local, self.scene, self._context)
            if not self.show_markers:
                self._draw_labels(local)
            self._context.readDepthMap = mujoco.mjtDepthMap.mjDEPTH_ZERONEAR
            mujoco.mjr_readPixels(self._pixels, self._depth, local, self._context)
        finally:
            mujoco.mjr_setBuffer(target, context)
        mask = self._depth < 1 - 1e-6
        if not self.show_markers:
            # Text labels extend beyond the physical face silhouette.
            mask |= np.any(self._pixels != 0, axis=2)
        self._host_pixels[mask] = self._pixels[mask]
        # Establish 2D state even when face labels are suppressed for markers.
        # mjr_drawPixels retains the preceding GL depth/lighting state.
        mujoco.mjr_rectangle(box, 0, 0, 0, 0)
        mujoco.mjr_drawPixels(self._host_pixels.reshape(-1), None, box, context)

    def close(self) -> None:
        """Release widget GPU resources while its OpenGL context is current."""
        if self._context is not None:
            self._context.free()
            self._context = None
        self._closed = True
