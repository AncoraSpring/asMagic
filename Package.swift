// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "asMagic",
    platforms: [.iOS(.v15), .macOS(.v12), .visionOS(.v1)],
    products: [
        .library(name: "asDevice", targets: ["asDevice"]),
        .library(name: "AsDeviceCore", targets: ["AsDeviceCore"]),
        .library(name: "asTriad", targets: ["asTriad"]),
        .executable(name: "asDeviceExample", targets: ["asDeviceExample"]),
        .executable(name: "asDeviceDiscoveryExample", targets: ["asDeviceDiscoveryExample"]),
    ],
    targets: [
        .target(name: "asDevice", path: "swift/Sources/asDevice", resources: [.copy("Models")]),
        .target(name: "AsDeviceCore", dependencies: ["asDevice"], path: "swift/Compatibility/AsDeviceCore"),
        .target(name: "asTriad", path: "swift/Sources/asTriad"),
        .executableTarget(name: "asDeviceExample", dependencies: ["asDevice"], path: "swift/Examples/asDeviceExample"),
        .executableTarget(name: "asDeviceDiscoveryExample", dependencies: ["asDevice"], path: "swift/Examples/asDeviceDiscoveryExample"),
        .testTarget(name: "asDeviceTests", dependencies: ["asDevice"], path: "swift/Tests/asDeviceTests"),
        .testTarget(name: "asDeviceCompatibilityTests", dependencies: ["asDevice", "AsDeviceCore"], path: "swift/Tests/asDeviceCompatibilityTests"),
        .testTarget(name: "asTriadTests", dependencies: ["asTriad"], path: "swift/Tests/asTriadTests"),
    ]
)
