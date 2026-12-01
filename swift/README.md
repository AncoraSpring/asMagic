# asMagic for Swift

Use `asDevice` to work with device coordinates and `asTriad` to render RGB coordinate frames in RealityKit.

## Install with Xcode

1. Open **File → Add Package Dependencies** and enter `https://github.com/AncoraSpring/asMagic.git`.
2. Select **Up to Next Major Version** from **1.7.0**.
3. Add `asDevice`, `asTriad`, or both to your target.

For local installation, download and extract the [Swift-only source package](https://github.com/AncoraSpring/asMagic/releases/download/v1.7.0/asMagic-Swift-1.7.0.zip). In the package picker, choose **Add Local** and select the extracted folder containing `Package.swift`.

Requires Xcode 15 or later. Deployment targets start at iOS 15, macOS 12, and visionOS 1.

## Install with Swift Package Manager

In your manifest’s package dependencies, add the repository.

```swift
.package(url: "https://github.com/AncoraSpring/asMagic.git", from: "1.7.0")
```

Use the products in the target’s dependencies.

```swift
.product(name: "asDevice", package: "asMagic"),
.product(name: "asTriad", package: "asMagic")
```

## Transform device coordinates

`asDevice` bundles device models. Frame `01` is the display reference and frame `11` is the main rear camera’s cover reference on iPhone 17 Pro. Positions are in meters.

```swift
import asDevice

let frames = try DeviceFrames(modelKey: "iPhone17Pro", orientation: .portrait)
let screenFromCameraCover = try frames.transform(target: "01", source: "11")
print(screenFromCameraCover.columns.3)
```

Use `DeviceWorld` for multiple tracked devices and `RigidTransform` to compose transforms. Camera-cover references describe nominal device geometry. Optical alignment requires calibration for the physical camera. [Device coordinate standard](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/device-coordinate-standard) · [Model reference](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/device-coordinate-standard/models)

## Add RGB axes to a RealityKit scene

Create the coordinate frame on the main actor. The origin sphere’s diameter is specified in millimeters. RealityKit positions use meters.

```swift
import RealityKit
import asTriad

@MainActor
func addCoordinateFrame(to parent: Entity) throws {
    let frame = try asTriad(size: 20, axes: [.x, .z], showsLabels: false, appearance: .overlay)
    frame.setLabel("Screen 01", subtitle: "World origin")
    parent.addChild(frame.entity)
}
```

Use `setLabel(_:subtitle:)` to add a frame label. Use `axes` to select positive axes, `showsLabels` to toggle labels, and `setSize(_:)` to resize a frame in place. [Placement and customization](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/realitykit)

## Run the examples

From the package folder on macOS:

```sh
swift run asDeviceExample
swift run asDeviceDiscoveryExample
swift run --package-path swift/Examples/RealityKitDemo
swift test
```
