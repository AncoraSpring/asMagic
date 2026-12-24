# Changelog

## 1.9.0

- Subscribe to live ARKit points with `MocapSubscriber` or `subscribe("mocap", host)`. Read named positions in millimeters and joint rotations in the same lab frame as the [motion export](docs/mocap.md).
- Pass `take=` to record the readings on the same connection. Live frames keep the iPhone timestamps. C3D and trajectory CSV use the chosen output rate.

## 1.8.0

- Read ARKit joints from one iPhone in a right-handed, Z-up frame with `MocapSpace`. Set the origin and yaw for your lab.
- Record 17 or 91 points with `MocapTake` or `asmagic-mocap`. [Export C3D and CSV](docs/mocap.md) with tracking gaps, source timestamps, orientations and a coordinate definition.
- Accept ARKit's `limited` status in the unified body receiver. Existing ports, wire messages and raw coordinate units stay unchanged.

## 1.7.0

- Published the Python SDK on PyPI as `asmagic`, including the stream receivers, asTriad, asDevice, and asCube.
- Added the `asDevice` Swift package product and an independent Swift source download for local Xcode installation.
- Included the asDevice 0.3.2 model catalog with rounded iPad Pro keys in both SDKs. Existing model keys remain available.

## 1.6.0

- Added the `asTriad` Swift package product for RealityKit.
- Added frame labels with an optional subtitle in Swift and Python. The Python label follows the frame in MuJoCo and exposes a world-space anchor for other renderers.

## 1.4.0

- Import `asDevice`, `asTriad`, and `asCube` directly after installing the asMagic SDK. The same components are available from `asMagic` under their full names.

## 1.3.0

- Add the `asMagic` Python entry point for stream receivers and the bundled `Device`, `Triad`, and `Cube` modules.
- Include the asDevice 0.3.1a1 model catalog, asTriad 0.12.0 frame and export API, and asCube 0.4.0 geometry and ArUco tools.
- Preserve `asmagic` receiver imports, stream formats, and USB and diagnostic commands.
- Set the minimum Python version to 3.10 for the bundled geometry modules.
