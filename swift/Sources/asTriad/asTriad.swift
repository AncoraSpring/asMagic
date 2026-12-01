import Foundation
import RealityKit
import simd
#if canImport(UIKit)
import UIKit
private typealias NativeColor = UIColor
#else
import AppKit
private typealias NativeColor = NSColor
#endif

/// Select the positive local axes displayed by a coordinate frame.
public struct TriadAxes: OptionSet, Hashable, Sendable {
    public let rawValue: UInt8

    public init(rawValue: UInt8) { self.rawValue = rawValue }

    public static let x = TriadAxes(rawValue: 1 << 0)
    public static let y = TriadAxes(rawValue: 1 << 1)
    public static let z = TriadAxes(rawValue: 1 << 2)
    public static let all: TriadAxes = [.x, .y, .z]
}

public enum TriadError: Error, LocalizedError {
    case invalidSize

    public var errorDescription: String? {
        "Sphere diameter must be a positive, finite number of millimeters representable in meters."
    }
}

/// A sphere-centered visual coordinate frame for RealityKit.
///
/// `size` is the sphere diameter in millimeters. Add `entity` to a scene or to
/// another entity; use its RealityKit transform to position the frame in meters.
@MainActor
public final class asTriad {
    public enum Appearance: Sendable {
        /// Scene lighting and axis letters fixed to the frame.
        case scene
        /// Scene lighting with axis letters that face the camera.
        case cameraFacing
        /// Unlit colors with axis letters that face the camera.
        case overlay
    }

    /// The scene node whose local origin is the center of the sphere.
    public let entity: Entity

    /// Sphere diameter in millimeters. Change it with `setSize(_:)`.
    public private(set) var size: Float

    /// Visible local axes. Their labels follow the same selection.
    public var axes: TriadAxes {
        didSet { updateVisibility() }
    }

    /// Display X, Y and Z labels beside the selected axis endpoints.
    public var showsLabels: Bool {
        didSet { updateVisibility() }
    }

    private let geometry: Entity
    private let appearance: Appearance
    private var frameLabel: TriadFrameLabel?
    private var arrows: [ModelEntity] = []
    private var labels: [ModelEntity] = []
    private let axisOptions: [TriadAxes] = [.x, .y, .z]
    private static let axisNames = ["X", "Y", "Z"]
    private static let sphereMesh = MeshResource.generateSphere(radius: 0.5)
    private static var sharedArrowMesh: MeshResource?
    private static let axisLabelMeshes = axisNames.map {
        MeshResource.generateText($0, extrusionDepth: 0.008, font: .systemFont(ofSize: 1))
    }
    private let axisColors: [SIMD3<Float>] = [
        [0.81, 0.27, 0.30], [0.09, 0.54, 0.41], [0.14, 0.44, 0.75],
    ]

    /// Create a frame using the sphere diameter in millimeters.
    /// - Throws: `TriadError.invalidSize` for an invalid diameter, or a
    ///   RealityKit error if mesh creation fails.
    public convenience init(size: Float = 20, axes: TriadAxes = .all, showsLabels: Bool = true) throws {
        try self.init(size: size, axes: axes, showsLabels: showsLabels, appearance: .scene)
    }

    /// Create a frame with a preset for axis-letter orientation and lighting.
    public init(size: Float = 20, axes: TriadAxes = .all, showsLabels: Bool = true,
                appearance: Appearance) throws {
        try Self.validate(size)
        self.size = size
        self.axes = axes
        self.showsLabels = showsLabels
        self.appearance = appearance
        entity = Entity()
        entity.name = "asTriad"
        geometry = Entity()
        geometry.name = "asTriad.geometry"
        entity.addChild(geometry)

        let sphere = ModelEntity(
            mesh: Self.sphereMesh,
            materials: [material([0.85, 0.88, 0.93])]
        )
        sphere.name = "origin"
        geometry.addChild(sphere)

        let arrowMesh = try Self.sharedArrowMesh ?? MeshResource.generate(from: [ArrowMesh.descriptor()])
        Self.sharedArrowMesh = arrowMesh
        let rotations = [
            simd_quatf(angle: -.pi / 2, axis: [0, 0, 1]),
            simd_quatf(angle: 0, axis: [0, 1, 0]),
            simd_quatf(angle: .pi / 2, axis: [1, 0, 0]),
        ]
        for index in 0..<3 {
            let arrow = ModelEntity(mesh: arrowMesh, materials: [material(axisColors[index])])
            arrow.name = Self.axisNames[index].lowercased()
            arrow.orientation = rotations[index]
            geometry.addChild(arrow)
            arrows.append(arrow)
        }
        geometry.scale = SIMD3(repeating: size / 1000)
        updateVisibility()
    }

    /// Set the sphere diameter in millimeters, scaling all geometry together.
    /// The scene node's position, orientation and parent are retained.
    public func setSize(_ size: Float) throws {
        try Self.validate(size)
        self.size = size
        geometry.scale = SIMD3(repeating: size / 1000)
    }

    /// Display a camera-facing text mesh below the origin sphere. The optional
    /// subtitle appears on a second line. A nil or blank title removes the label.
    /// Call again to update the text. Identical text reuses the existing meshes.
    public func setLabel(_ title: String?, subtitle: String? = nil, accessibilityLabel: String? = nil) {
        guard let title = TriadFrameLabel.text(title) else {
            frameLabel?.entity.removeFromParent()
            frameLabel = nil
            return
        }
        let subtitle = TriadFrameLabel.text(subtitle)
        if frameLabel?.title != title || frameLabel?.subtitle != subtitle {
            frameLabel?.entity.removeFromParent()
            let label = TriadFrameLabel(title: title, subtitle: subtitle)
            geometry.addChild(label.entity)
            frameLabel = label
        }
        let name = accessibilityLabel ?? title
        frameLabel?.setAccessibilityLabel(subtitle.map { "\(name), \($0)" } ?? name)
    }

    private static func validate(_ size: Float) throws {
        guard size.isFinite, size > 0, size / 1000 > 0 else { throw TriadError.invalidSize }
    }

    private func material(_ color: SIMD3<Float>) -> any Material {
        let tint = NativeColor(red: CGFloat(color.x), green: CGFloat(color.y), blue: CGFloat(color.z), alpha: 1)
        if appearance == .overlay { return UnlitMaterial(color: tint) }
        return SimpleMaterial(color: tint, roughness: 0.65, isMetallic: false)
    }

    private func updateVisibility() {
        if showsLabels && labels.isEmpty { createLabels() }
        for index in 0..<3 {
            let visible = axes.contains(axisOptions[index])
            arrows[index].isEnabled = visible
            if !labels.isEmpty { labels[index].isEnabled = visible && showsLabels }
        }
    }

    private func createLabels() {
        for index in 0..<3 {
            let mesh = Self.axisLabelMeshes[index]
            let label = ModelEntity(mesh: mesh, materials: [material(axisColors[index])])
            label.name = "\(Self.axisNames[index].lowercased()).label"
            let bounds = mesh.bounds
            let scale: Float = 0.32 / max(bounds.extents.y, 0.001)
            label.scale = SIMD3(repeating: scale)
            var position = SIMD3<Float>(repeating: 0)
            position[index] = 4.3
            if appearance != .scene {
                let pivot = Entity()
                pivot.position = position
                Self.faceCamera(pivot)
                label.position = -bounds.center * scale
                pivot.addChild(label)
                geometry.addChild(pivot)
            } else {
                label.position = position - SIMD3(bounds.center.x, bounds.center.y, 0) * scale
                geometry.addChild(label)
            }
            labels.append(label)
        }
    }

    static func faceCamera(_ node: Entity) {
        if #available(iOS 18, macOS 15, visionOS 2, *) {
            node.components.set(BillboardComponent())
        }
    }
}
