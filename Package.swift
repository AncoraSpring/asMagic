// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "asMagic",
    platforms: [.iOS(.v15), .macOS(.v12), .visionOS(.v1)],
    products: [
        .library(name: "asTriad", targets: ["asTriad"]),
    ],
    targets: [
        .target(name: "asTriad", path: "swift/Sources/asTriad"),
        .testTarget(name: "asTriadTests", dependencies: ["asTriad"], path: "swift/Tests/asTriadTests"),
    ]
)
