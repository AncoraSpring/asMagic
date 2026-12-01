import RealityKit
import XCTest
@testable import asTriad

final class asTriadTests: XCTestCase {
    @MainActor
    func testPhysicalDimensionsAndPositiveAxisDirections() throws {
        let frame = try asTriad(size: 20, showsLabels: false)
        let bounds = frame.entity.visualBounds(relativeTo: frame.entity)
        for index in 0..<3 {
            XCTAssertEqual(bounds.min[index], -0.010, accuracy: 0.0001)
            XCTAssertEqual(bounds.max[index], 0.080, accuracy: 0.0001)
        }
        for (index, name) in ["x", "y", "z"].enumerated() {
            let arrow = try XCTUnwrap(frame.entity.findEntity(named: name))
            var direction = SIMD3<Float>(repeating: 0)
            direction[index] = 1
            let actual = arrow.orientation.act([0, 1, 0])
            XCTAssertLessThan(simd_length(actual - direction), 0.00001)
        }
        let origin = try XCTUnwrap(frame.entity.findEntity(named: "origin"))
        XCTAssertEqual(origin.position(relativeTo: frame.entity), .zero)
    }

    @MainActor
    func testResizingRetainsPlacementAndGeometryIdentity() throws {
        let parent = Entity()
        let frame = try asTriad(size: 20, showsLabels: false)
        parent.addChild(frame.entity)
        frame.entity.position = [0.1, 0.2, 0.3]
        frame.entity.orientation = simd_quatf(angle: 0.8, axis: [0, 1, 0])
        let transform = frame.entity.transform
        let arrow = frame.entity.findEntity(named: "x")
        try frame.setSize(30)
        XCTAssertEqual(frame.size, 30)
        XCTAssertTrue(frame.entity.parent === parent)
        XCTAssertTrue(frame.entity.findEntity(named: "x") === arrow)
        XCTAssertEqual(frame.entity.transform, transform)
        let bounds = frame.entity.visualBounds(relativeTo: frame.entity)
        XCTAssertEqual(bounds.max.x, 0.120, accuracy: 0.0001)
        XCTAssertEqual(bounds.min.x, -0.015, accuracy: 0.0001)
    }

    @MainActor
    func testAxisAndLabelVisibilityAndVisualComponents() throws {
        let frame = try asTriad(size: 20, showsLabels: false)
        frame.axes = [.x, .z]
        frame.showsLabels = true
        for name in ["x", "x.label", "z", "z.label", "origin"] {
            XCTAssertTrue(try XCTUnwrap(frame.entity.findEntity(named: name)).isEnabled)
        }
        for name in ["y", "y.label"] {
            XCTAssertFalse(try XCTUnwrap(frame.entity.findEntity(named: name)).isEnabled)
        }
        frame.axes = []
        frame.showsLabels = false
        XCTAssertTrue(try XCTUnwrap(frame.entity.findEntity(named: "origin")).isEnabled)

        func check(_ entity: Entity) {
            XCTAssertNil(entity.components[PhysicsBodyComponent.self])
            XCTAssertNil(entity.components[CollisionComponent.self])
            for child in entity.children { check(child) }
        }
        check(frame.entity)
    }

    @MainActor
    func testInvalidSizePreservesCurrentFrame() throws {
        let frame = try asTriad(size: 20, showsLabels: false)
        for invalid: Float in [0, -1, .nan, .infinity, .leastNonzeroMagnitude] {
            XCTAssertThrowsError(try asTriad(size: invalid))
            XCTAssertThrowsError(try frame.setSize(invalid))
            XCTAssertEqual(frame.size, 20)
        }
    }

    @MainActor
    func testFrameLabelTracksOriginAndResizesWithIt() throws {
        let frame = try asTriad(size: 20, showsLabels: false, appearance: .overlay)
        let scene = Entity()
        scene.addChild(frame.entity)
        frame.entity.position = [0.3, 0.1, -0.5]
        frame.setLabel("iPad Pro₀₁", subtitle: "World origin", accessibilityLabel: "iPad Pro, frame 01")

        let label = try XCTUnwrap(frame.entity.findEntity(named: "asTriad.label"))
        let title = try XCTUnwrap(label.findEntity(named: "title") as? ModelEntity)
        XCTAssertEqual(label.position(relativeTo: scene), frame.entity.position(relativeTo: scene))
        XCTAssertNotNil(title.model?.mesh)
        XCTAssertNotNil(label.findEntity(named: "subtitle"))
        let bounds = label.visualBounds(relativeTo: frame.entity)
        XCTAssertLessThan(bounds.max.y, -0.010)
        XCTAssertEqual(bounds.center.x, 0, accuracy: 0.0001)
        if #available(macOS 15, iOS 18, visionOS 2, *) {
            XCTAssertNotNil(label.components[BillboardComponent.self])
        }
        if #available(macOS 14, iOS 17, *) {
            XCTAssertTrue(label.components[AccessibilityComponent.self]?.isAccessibilityElement == true)
        }

        frame.setLabel("iPad Pro₀₁", subtitle: "World origin")
        XCTAssertTrue(label === frame.entity.findEntity(named: "asTriad.label"))
        try frame.setSize(40)
        XCTAssertEqual(label.visualBounds(relativeTo: frame.entity).max.y, bounds.max.y * 2, accuracy: 0.0001)

        frame.setLabel("Stream start")
        XCTAssertNil(label.parent)
        XCTAssertNil(frame.entity.findEntity(named: "subtitle"))
        frame.setLabel(" \n ")
        XCTAssertNil(frame.entity.findEntity(named: "asTriad.label"))
    }

    @MainActor
    func testOverlayUsesUnlitMaterialsAndCenteredAxisLetters() throws {
        let frame = try asTriad(appearance: .overlay)
        let origin = try XCTUnwrap(frame.entity.findEntity(named: "origin") as? ModelEntity)
        XCTAssertTrue(origin.model?.materials.first is UnlitMaterial)
        let letter = try XCTUnwrap(frame.entity.findEntity(named: "x.label") as? ModelEntity)
        let pivot = try XCTUnwrap(letter.parent)
        XCTAssertTrue(letter.model?.materials.first is UnlitMaterial)
        XCTAssertEqual(pivot.position.x, 4.3, accuracy: 0.0001)
        XCTAssertLessThan(simd_length(letter.visualBounds(relativeTo: pivot).center), 0.0001)
        if #available(macOS 15, iOS 18, visionOS 2, *) {
            XCTAssertNotNil(pivot.components[BillboardComponent.self])
        }
    }

    func testConeProportionsAndTriangleWinding() {
        XCTAssertEqual(ArrowMesh.headHeight, 2 * ArrowMesh.headRadius)
        XCTAssertEqual(ArrowMesh.shaftLength + ArrowMesh.headHeight, ArrowMesh.length)
        let descriptor = ArrowMesh.descriptor()
        let positions = Array(descriptor.positions)
        let normals = Array(descriptor.normals!)
        guard case .triangles(let triangles) = descriptor.primitives else {
            return XCTFail("Expected a triangle mesh")
        }
        for index in stride(from: 0, to: triangles.count, by: 3) {
            let ids = triangles[index..<index + 3].map(Int.init)
            let faceNormal = simd_cross(positions[ids[1]] - positions[ids[0]], positions[ids[2]] - positions[ids[0]])
            let expected = normals[ids[0]] + normals[ids[1]] + normals[ids[2]]
            XCTAssertGreaterThan(simd_dot(faceNormal, expected), 0)
        }
    }
}
