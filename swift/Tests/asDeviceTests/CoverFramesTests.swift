import XCTest
import simd
@testable import asDevice

final class CoverFramesTests: XCTestCase {
    func testCurrentProfileHasElevenCoverFramesAndNoPrimes() throws {
        let model = try DeviceModel.load()
        XCTAssertEqual(model.definitionRevision, 5)
        XCTAssertEqual(model.definitionNames.count, 11)
        XCTAssertTrue(model.definitionNames.allSatisfy { !$0.contains("'") })
        for orientation in DisplayOrientation.allCases {
            let frames = try DeviceFrames(model: model, orientation: orientation)
            for code in ["11", "12", "13", "15", "16"] {
                let pose = try frames.transform(target: "01", source: code)
                let depth = ["11", "12", "16"].contains(code) ? 0.01318 : 0.01130
                XCTAssertEqual(pose.columns.3.z, -depth, accuracy: 1e-12)
                XCTAssertEqual(pose * SIMD4<Double>(1, 2, 3, 0), SIMD4(-1, 2, -3, 0))
            }
            XCTAssertEqual(try frames.resolveFrame("14").originIn01M.z, 0)
            XCTAssertThrowsError(try frames.resolveFrame("11'''"))
        }
    }

    func testKnownCoverPointAndCanonicalResource() throws {
        let frames = try DeviceFrames()
        let point = try frames.transform(target: "01", source: "11") * SIMD4<Double>(0.01, 0.02, 0.03, 1)
        XCTAssertEqual(point.x, 0.031395, accuracy: 1e-12)
        XCTAssertEqual(point.y, -0.001555, accuracy: 1e-12)
        XCTAssertEqual(point.z, -0.04318, accuracy: 1e-12)
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<4 { root.deleteLastPathComponent() }
        let source = root.appendingPathComponent("swift/Sources/asDevice/Models/iPhone17Pro.r5.json")
        let bundled = try XCTUnwrap(Bundle.module.url(forResource: "iPhone17Pro.r5", withExtension: "json", subdirectory: "Models"))
        XCTAssertEqual(try Data(contentsOf: source), try Data(contentsOf: bundled))
    }
}
