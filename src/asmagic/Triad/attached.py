"""Run world, body, and site frames in MuJoCo's standard passive viewer.

Run ``asTriad attached`` (macOS: ``mjpython -m asmagic.Triad attached``).
"""

from __future__ import annotations

import argparse
from pathlib import Path
import time

import mujoco
import numpy as np

from .core import asTriad
from .viewer import TriadOverlay
from .demo import make_camera, write_png


XML = """
<mujoco model="asTriad object attachment">
  <option timestep="0.002"/>
  <visual>
    <global offwidth="1200" offheight="800"/>
    <headlight ambient="0.5 0.5 0.5" diffuse="0.7 0.7 0.7"/>
  </visual>
  <asset>
    <texture name="grid" type="2d" builtin="checker" rgb1="0.15 0.18 0.23"
             rgb2="0.12 0.15 0.20" width="512" height="512"/>
    <material name="floor" texture="grid" texrepeat="20 20"/>
  </asset>
  <worldbody>
    <light pos="0 -0.4 0.8" dir="0 0 -1"/>
    <geom type="plane" size="0.5 0.5 0.001" material="floor"/>
    <body name="object" pos="0.015 0.015 0.10">
      <freejoint/>
      <geom name="box" type="box" size="0.025 0.025 0.025"
            mass="0.15" rgba="0.45 0.52 0.65 1"/>
      <site name="corner" pos="0.025 0.025 0.025" euler="0 0 45"
            size="0.001" rgba="1 0.8 0.3 1"/>
    </body>
  </worldbody>
</mujoco>
"""


def make_simulation():
    model = mujoco.MjModel.from_xml_string(XML)
    data = mujoco.MjData(model)
    data.qvel[:] = [0.14, -0.02, 0, 0.4, 0.2, 1.8]
    mujoco.mj_forward(model, data)
    frames = [
        asTriad(size=10, name="world", position=(-0.055, -0.055, 0.005)),
        asTriad(size=10, name="object").attach(
            model, body="object", offset=(0, 0, 0.027)
        ),
        asTriad(size=6, name="corner").attach(model, site="corner"),
    ]
    return model, data, frames


def render(model, data, frames, output: Path):
    width, height = 1200, 800
    gl = mujoco.GLContext(width, height)
    context = None
    try:
        gl.make_current()
        context = mujoco.MjrContext(model, mujoco.mjtFontScale.mjFONTSCALE_150)
        mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, context)
        scene = mujoco.MjvScene(
            model,
            maxgeom=max(
                1000,
                model.ngeom
                + model.nsite
                + sum(frame.geom_count for frame in frames)
                + 128,
            ),
        )
        camera = make_camera(0.5)
        camera.lookat[:] = (0.01, -0.005, 0.035)
        mujoco.mjv_updateScene(
            model,
            data,
            mujoco.MjvOption(),
            None,
            camera,
            mujoco.mjtCatBit.mjCAT_ALL,
            scene,
        )
        for frame in frames:
            frame.append_to_scene(scene, data=data)
        viewport = mujoco.MjrRect(0, 0, width, height)
        mujoco.mjr_render(viewport, scene, context)
        for frame in frames:
            frame.draw_labels(scene, viewport, context)
        pixels = np.empty((height, width, 3), dtype=np.uint8)
        mujoco.mjr_readPixels(pixels, None, viewport, context)
        write_png(output, np.flipud(pixels))
    finally:
        if context:
            context.free()
        gl.free()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="asTriad attached", description=__doc__)
    parser.add_argument(
        "--seconds", type=float, help="optional viewer duration for smoke checks"
    )
    args = parser.parse_args(argv)
    model, data, frames = make_simulation()
    from mujoco import viewer as native_viewer

    def key_callback(key):
        if key in map(ord, "xXyYzZ"):
            axis = chr(key).lower()
            visible = axis not in frames[0].axes
            for frame in frames:
                frame.set_axis_visible(axis, visible)

    overlay = TriadOverlay(model, frames)
    with native_viewer.launch_passive(model, data, key_callback=key_callback) as viewer:
        with viewer.lock():
            camera = make_camera(0.5)
            viewer.cam.lookat[:] = (0.01, -0.005, 0.035)
            viewer.cam.distance = camera.distance
            viewer.cam.azimuth = camera.azimuth
            viewer.cam.elevation = camera.elevation
        start = time.monotonic()
        while viewer.is_running():
            tick = time.monotonic()
            if args.seconds is not None and tick - start >= args.seconds:
                break
            with viewer.lock():
                for _ in range(5):
                    mujoco.mj_step(model, data)
                mujoco.mj_forward(model, data)
            overlay.update(viewer, data)
            viewer.sync()
            time.sleep(max(0, 0.01 - (time.monotonic() - tick)))
    print(f"Simulated {data.time:.3f} s with {len(frames)} coordinate frames")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
