import XCTest
import simd
@testable import asDevice

final class CoordinateTests: XCTestCase {
    func testScreenFramesHaveProperRotationsAndBackPlane() throws {
        let profile = DeviceProfile.illustrative
        for frame in ["00", "01", "02", "03", "04"] {
            let t = try XCTUnwrap(profile.screenTransform(frame: frame))
            let r = simd_double3x3(SIMD3(t.columns.0.x, t.columns.0.y, t.columns.0.z),
                                  SIMD3(t.columns.1.x, t.columns.1.y, t.columns.1.z),
                                  SIMD3(t.columns.2.x, t.columns.2.y, t.columns.2.z))
            XCTAssertEqual(simd_determinant(r), 1, accuracy: 1e-12)
        }
        let inward = try XCTUnwrap(profile.screenTransform(frame: "02"))
        XCTAssertEqual(inward * SIMD4(0, 0, 1, 0), SIMD4(0, 0, -1, 0))
        XCTAssertEqual(inward * SIMD4(0, 1, 0, 0), SIMD4(0, -1, 0, 0))
        XCTAssertNil(profile.screenTransform(frame: "11"))
        XCTAssertNil(profile.screenTransform(frame: "11'''"))
    }

    func testRearFrameUsesRearOutwardAxesInAllDisplayOrientations() throws {
        var profile = DeviceProfile.illustrative
        for orientation in DisplayOrientation.allCases {
            profile.orientation = orientation
            let rear = try XCTUnwrap(profile.screenTransform(frame: "03"))
            XCTAssertEqual(rear * SIMD4(0, 0, 0, 1), SIMD4(0, 0, -profile.screenToBackM, 1))
            XCTAssertEqual(rear * SIMD4(0.01, 0.02, 0.03, 0), SIMD4(-0.01, 0.02, -0.03, 0))
            let point = rear * SIMD4(0.01, 0.02, 0.03, 1)
            XCTAssertEqual(point.x, -0.01, accuracy: 1e-12)
            XCTAssertEqual(point.y, 0.02, accuracy: 1e-12)
            XCTAssertEqual(point.z, -0.038, accuracy: 1e-12)
        }
    }

    func testInterfaceOrientationMapsToPortraitMechanicalFrame() {
        let expected: [DisplayOrientation: SIMD4<Double>] = [
            .portrait: SIMD4(1, 0, 0, 0), .portraitUpsideDown: SIMD4(-1, 0, 0, 0),
            .landscapeLeft: SIMD4(0, 1, 0, 0), .landscapeRight: SIMD4(0, -1, 0, 0)
        ]
        for (orientation, xAxis) in expected {
            XCTAssertEqual(orientation.portraitFromDisplay * SIMD4(1, 0, 0, 0), xAxis)
            XCTAssertEqual(orientation.portraitFromDisplay * SIMD4(0, 0, 1, 0), SIMD4(0, 0, 1, 0))
        }
        var profile = DeviceProfile.illustrative
        for orientation in DisplayOrientation.allCases {
            profile.orientation = orientation
            let upperLeft = SIMD4(-profile.displayWidthM / 2, profile.displayHeightM / 2, 0, 1)
            XCTAssertEqual(profile.screenTransform(frame: "04")?.columns.3, upperLeft)
        }
    }

    func testExportAndValidation() throws {
        let profile = DeviceProfile.illustrative
        XCTAssertEqual(try DeviceProfile.decode(profile.jsonData()), profile)
        var invalid = profile
        invalid.widthM = .nan
        XCTAssertThrowsError(try invalid.jsonData())
        invalid = profile
        invalid.deviceID = "device:01"
        XCTAssertThrowsError(try invalid.jsonData())
        let json = """
        {"schema_version":"9","unit":"m","device_id":"one","model":"test","width_m":0.1,
         "height_m":0.2,"screen_to_back_m":0.01,"orientation":"portrait","measurement_status":"illustrative"}
        """
        XCTAssertThrowsError(try DeviceProfile.decode(Data(json.utf8)))
    }

    func testSharedPythonConformanceFixture() throws {
        struct Fixture: Decodable {
            struct PointCase: Decodable {
                let target: String
                let source: String
                let point: [Double]
                let expected: [Double]
            }
            struct OrientationCase: Decodable {
                let orientation: DisplayOrientation
                let display_x_in_portrait: [Double]
            }
            let profile: DeviceProfile
            let point_cases: [PointCase]
            let orientation_cases: [OrientationCase]
        }
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<4 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("schema/conformance-v0.1.json"))
        let fixture = try JSONDecoder().decode(Fixture.self, from: data)
        try fixture.profile.validate()
        for test in fixture.point_cases {
            XCTAssertEqual(test.target, "01")
            let transform = try XCTUnwrap(fixture.profile.screenTransform(frame: test.source))
            let result = transform * SIMD4(test.point[0], test.point[1], test.point[2], 1)
            for i in 0..<3 { XCTAssertEqual(result[i], test.expected[i], accuracy: 1e-12) }
        }
        for test in fixture.orientation_cases {
            let result = test.orientation.portraitFromDisplay * SIMD4(1, 0, 0, 0)
            for i in 0..<3 { XCTAssertEqual(result[i], test.display_x_in_portrait[i], accuracy: 1e-12) }
        }
    }
}
