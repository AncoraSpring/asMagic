import Foundation
import RealityKit
#if canImport(UIKit)
import UIKit
private typealias LabelColor = UIColor
#else
import AppKit
private typealias LabelColor = NSColor
#endif

@MainActor
final class TriadFrameLabel {
    let title: String
    let subtitle: String?
    let entity = Entity()
    private var spokenName: String?

    init(title: String, subtitle: String?) {
        self.title = title
        self.subtitle = subtitle
        entity.name = "asTriad.label"
        // Rotating around the origin keeps the label below the sphere in the camera plane.
        asTriad.faceCamera(entity)

        let titleMesh = MeshResource.generateText(title, extrusionDepth: 0.02,
            font: .systemFont(ofSize: 1.05, weight: .semibold), alignment: .center)
        let subtitleMesh = subtitle.map {
            MeshResource.generateText($0, extrusionDepth: 0.02,
                font: .systemFont(ofSize: 0.82), alignment: .center)
        }
        let padding: Float = 0.16
        let top: Float = -0.72
        var bottom = addLine(titleMesh, top: top - padding, name: "title", color: .white)
        if let subtitleMesh {
            bottom = addLine(subtitleMesh, top: bottom - 0.12, name: "subtitle",
                color: LabelColor(white: 0.84, alpha: 1))
        }
        bottom -= padding

        let width = max(titleMesh.bounds.extents.x, subtitleMesh?.bounds.extents.x ?? 0) + 0.64
        let plate = ModelEntity(mesh: .generatePlane(width: width, height: top - bottom, cornerRadius: 0.15),
            materials: [UnlitMaterial(color: LabelColor(white: 0.08, alpha: 1))])
        plate.name = "background"
        plate.position.y = (top + bottom) / 2
        entity.addChild(plate)
    }

    static func text(_ value: String?) -> String? {
        guard let value = value?.trimmingCharacters(in: .whitespacesAndNewlines), !value.isEmpty else { return nil }
        return value
    }

    func setAccessibilityLabel(_ name: String) {
        guard name != spokenName else { return }
        spokenName = name
        if #available(iOS 17, macOS 14, *) {
            var accessibility = AccessibilityComponent()
            accessibility.isAccessibilityElement = true
            accessibility.label = LocalizedStringResource(stringLiteral: name)
            entity.components.set(accessibility)
        }
    }

    private func addLine(_ mesh: MeshResource, top: Float, name: String, color: LabelColor) -> Float {
        let bounds = mesh.bounds
        let line = ModelEntity(mesh: mesh, materials: [UnlitMaterial(color: color)])
        line.name = name
        line.position = [-bounds.center.x, top - bounds.max.y, 0.01 - bounds.min.z]
        entity.addChild(line)
        return top - bounds.extents.y
    }
}
