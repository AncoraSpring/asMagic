// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "asTriadRealityKitDemo",
    platforms: [.macOS(.v12)],
    dependencies: [.package(name: "asTriad", path: "../../..")],
    targets: [
        .executableTarget(
            name: "asTriadRealityKitDemo",
            dependencies: [.product(name: "asTriad", package: "asTriad")]
        ),
    ]
)
