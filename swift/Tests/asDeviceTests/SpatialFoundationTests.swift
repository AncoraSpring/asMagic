import XCTest
import simd
@testable import asDevice

final class SpatialFoundationTests: XCTestCase {
    private func descriptor(_ id: String = "phone-1", revision: Int = 5,
                            orientation: DisplayOrientation = .landscapeLeft) throws -> DeviceDescriptor {
        try DeviceDescriptor(deviceID: id, modelKey: "iPhone17Pro", definitionRevision: revision,
                             orientation: orientation)
    }

    private func sample(_ id: String = "phone-1", time: Double = 10, space: String = "tracking-1",
                        position: SIMD3<Double> = .zero, revision: Int = 5) throws -> DevicePoseSample {
        try DevicePoseSample(descriptor: descriptor(id, revision: revision), trackingSpaceID: space,
                             timestampSeconds: time, trackingFrom01: RigidTransform(translationM: position))
    }

    private func assertClose(_ a: SIMD3<Double>, _ b: SIMD3<Double>, file: StaticString = #filePath,
                             line: UInt = #line) {
        for i in 0..<3 { XCTAssertEqual(a[i], b[i], accuracy: 1e-12, file: file, line: line) }
    }

    func testRigidCompositionInverseDirectionsAndJSONRows() throws {
        let a = try RigidTransform(rows: [[0, -1, 0, 0.5], [1, 0, 0, 0.25], [0, 0, 1, 0.125], [0, 0, 0, 1]])
        let b = try RigidTransform(translationM: SIMD3(0.1, 0.2, 0.3))
        let p = SIMD3<Double>(0.03, -0.02, 0.04)
        assertClose((a * b).applyPoint(p), a.applyPoint(b.applyPoint(p)))
        assertClose(a.inverse.applyPoint(a.applyPoint(p)), p)
        assertClose(a.applyDirection(SIMD3(1, 0, 0)), SIMD3(0, 1, 0))
        let json = try JSONEncoder().encode(a)
        XCTAssertEqual(try JSONDecoder().decode([[Double]].self, from: json), a.rows)
        let restored = try JSONDecoder().decode(RigidTransform.self, from: json)
        assertClose(restored.applyPoint(p), a.applyPoint(p))
        var invalid = matrix_identity_double4x4
        invalid.columns.0.x = -1
        XCTAssertThrowsError(try RigidTransform(invalid))
        invalid.columns.0.x = 1.01
        XCTAssertThrowsError(try RigidTransform(invalid))
        invalid.columns.0.x = .nan
        XCTAssertThrowsError(try RigidTransform(invalid))
        XCTAssertThrowsError(try JSONDecoder().decode(RigidTransform.self, from: Data("[[1]]".utf8)))
    }

    func testDiscoveryMetadataRoundTripAndValidatedDecoding() throws {
        let device = try descriptor()
        XCTAssertTrue(DeviceModel.supports(modelKey: device.modelKey, revision: device.definitionRevision))
        XCTAssertFalse(DeviceModel.supports(modelKey: "iPhone17Pro", revision: 99))
        XCTAssertEqual(try JSONDecoder().decode(DeviceDescriptor.self, from: JSONEncoder().encode(device)), device)
        let future = try DeviceDescriptor(deviceID: "future-phone", modelKey: "FuturePhone",
                                           definitionRevision: 1, orientation: .portrait)
        let decoded = try JSONDecoder().decode(DeviceDescriptor.self, from: JSONEncoder().encode(future))
        XCTAssertEqual(decoded, future)
        XCTAssertThrowsError(try decoded.makeFrames())
        var value = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(device)) as? [String: Any])
        value["definition_revision"] = 0
        XCTAssertThrowsError(try JSONDecoder().decode(DeviceDescriptor.self,
                                                     from: JSONSerialization.data(withJSONObject: value)))
        value["definition_revision"] = 5
        value["device_id"] = "phone:01"
        XCTAssertThrowsError(try JSONDecoder().decode(DeviceDescriptor.self,
                                                     from: JSONSerialization.data(withJSONObject: value)))
    }

    func testPoseSampleRoundTripAndReorientationKeepsPhysicalOrigins() throws {
        let pose = try sample(position: SIMD3(0.2, 0.3, 0.4))
        let decoded = try JSONDecoder().decode(DevicePoseSample.self, from: JSONEncoder().encode(pose))
        XCTAssertEqual(decoded, pose)
        let oldFrames = try pose.descriptor.makeFrames()
        for orientation in DisplayOrientation.allCases {
            let changed = try pose.reoriented(to: orientation)
            XCTAssertEqual(changed.timestampSeconds, pose.timestampSeconds)
            let newFrames = try changed.descriptor.makeFrames()
            for code in [DeviceFrameCode.reference, .rearBody, .mainCamera, .ultrawideCamera,
                         .lidar, .frontCamera, .flash, .telephotoCamera] {
                let oldOrigin = try oldFrames.resolveFrame(code).originIn01M
                let newOrigin = try newFrames.resolveFrame(code).originIn01M
                assertClose(pose.trackingFrom01.applyPoint(oldOrigin), changed.trackingFrom01.applyPoint(newOrigin))
            }
        }
        XCTAssertThrowsError(try sample(time: -.infinity))
        var value = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(pose)) as? [String: Any])
        value["unit"] = "mm"
        XCTAssertThrowsError(try JSONDecoder().decode(DevicePoseSample.self,
                                                     from: JSONSerialization.data(withJSONObject: value)))
    }

    func testUIGridAndTypedPointDirectionAPIs() throws {
        for orientation in DisplayOrientation.allCases {
            let frames = try DeviceFrames(orientation: orientation)
            let size = orientation.isLandscape ? SIMD2(2622, 1206) : SIMD2(1206, 2622)
            let centre = SIMD2(Double(size.x) / 2, Double(size.y) / 2)
            assertClose(try frames.pixelToFrame(centre, canvasSizePx: size), .zero)
            let pixel = SIMD2<Double>(102.5, 204.5)
            let p = try frames.pixelToFrame(pixel, canvasSizePx: size)
            let result = try frames.frameToPixel(p, canvasSizePx: size)
            XCTAssertEqual(result.x, pixel.x, accuracy: 1e-9)
            XCTAssertEqual(result.y, pixel.y, accuracy: 1e-9)
            assertClose(try frames.transformDirection(SIMD3(0, 0, 1), target: .reference, source: .mainCamera),
                        SIMD3(0, 0, -1))
            XCTAssertThrowsError(try frames.frameToPixel(SIMD3(0, 0, 0.1), canvasSizePx: size))
        }
        let frames = try DeviceFrames(uiViewportNativeM: SIMD4(0.01, 0.02, 0.05, 0.10))
        let origin = try frames.resolveFrame(.uiOrigin).originIn01M
        assertClose(try frames.pixelToFrame(.zero, canvasSizePx: SIMD2(800, 400)), origin)
    }

    func testFixedAndFollowingWorldsAndCrossDevicePoints() throws {
        let reference = try sample(position: SIMD3(0.2, 0.1, 0.5))
        let peer = try sample("phone-2", position: SIMD3(0.6, 0.3, 0.5))
        var fixed = try DeviceWorld(worldID: "lab", reference: reference)
        var following = try DeviceWorld(worldID: "lab-follow", reference: reference, mode: .referenceFollowing)
        try fixed.setDevice(peer)
        try following.setDevice(peer)
        assertClose(try fixed.position(deviceID: "phone-2", frame: .mainCamera), SIMD3(0.441395, 0.178445, -0.01318))
        let target = try fixed.frame(deviceID: "phone-1")
        let source = try fixed.frame(deviceID: "phone-2", code: .mainCamera)
        XCTAssertEqual(source.identifier, "phone-2:iPhone17Pro_11")
        assertClose(try fixed.transform(target: target, source: source).applyPoint(.zero),
                    SIMD3(0.441395, 0.178445, -0.01318))
        let moved = try sample(time: 11, position: SIMD3(0.3, 0.1, 0.5))
        try fixed.setDevice(moved)
        try following.setDevice(moved)
        assertClose(try fixed.position(deviceID: "phone-1"), SIMD3(0.1, 0, 0))
        assertClose(try following.position(deviceID: "phone-1"), .zero)
        assertClose(try following.position(deviceID: "phone-2"), SIMD3(0.3, 0.2, 0))
        XCTAssertThrowsError(try fixed.transform(target: target, source: source)) {
            XCTAssertEqual($0 as? DeviceSpaceError, .unsynchronizedSamples)
        }
        _ = try fixed.transform(target: target, source: source, maximumTimeSkewSeconds: 1)
    }

    func testWorldRejectsInvalidUpdatesWithoutChangingStateAndRemovesPeers() throws {
        var world = try DeviceWorld(worldID: "lab", reference: sample())
        try world.setDevice(sample("phone-2"))
        XCTAssertThrowsError(try world.setDevice(sample("phone-2", space: "other")))
        XCTAssertThrowsError(try world.setDevice(sample("phone-2", time: 9)))
        XCTAssertThrowsError(try world.setDevice(sample("phone-2", revision: 4)))
        XCTAssertEqual(try world.poseSample(deviceID: "phone-2").timestampSeconds, 10)
        XCTAssertThrowsError(try world.worldFromFrame(deviceID: "unknown"))
        XCTAssertThrowsError(try world.removeDevice("phone-1"))
        let snapshot = world
        try world.removeDevice("phone-2")
        XCTAssertEqual(world.deviceIDs, ["phone-1"])
        XCTAssertEqual(snapshot.deviceIDs, ["phone-1", "phone-2"])
    }

    func testSharedPythonContractIncludesAllOrientationsAndRotatedWorld() throws {
        struct Contract: Decodable {
            struct Case: Decodable { let orientation: DisplayOrientation; let code: String; let rows: [[Double]] }
            struct World: Decodable {
                let reference_rows: [[Double]]
                let peer_rows: [[Double]]
                let world_from_peer_main_rows: [[Double]]
            }
            let transforms: [Case]
            let world_case: World
        }
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<4 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("schema/swift-python-conformance-v0.1.json"))
        let contract = try JSONDecoder().decode(Contract.self, from: data)
        XCTAssertEqual(contract.transforms.count, 44)
        for c in contract.transforms {
            let actual = try DeviceFrames(orientation: c.orientation).transform(target: "01", source: c.code)
            for i in 0..<4 { for j in 0..<4 { XCTAssertEqual(actual[j][i], c.rows[i][j], accuracy: 1e-12) } }
        }
        let reference = try DevicePoseSample(descriptor: descriptor(), trackingSpaceID: "common", timestampSeconds: 1,
                                             trackingFrom01: RigidTransform(rows: contract.world_case.reference_rows))
        let peer = try DevicePoseSample(descriptor: descriptor("phone-2"), trackingSpaceID: "common", timestampSeconds: 1,
                                        trackingFrom01: RigidTransform(rows: contract.world_case.peer_rows))
        var world = try DeviceWorld(worldID: "lab", reference: reference)
        try world.setDevice(peer)
        let actual = try world.worldFromFrame(deviceID: "phone-2", frame: .mainCamera).rows
        for i in 0..<4 { for j in 0..<4 {
            XCTAssertEqual(actual[i][j], contract.world_case.world_from_peer_main_rows[i][j], accuracy: 1e-12)
        } }
    }
}
