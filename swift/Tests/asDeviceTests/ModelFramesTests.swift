import XCTest
import simd
@testable import asDevice

final class ModelFramesTests: XCTestCase {
    func testBundledModelMatchesCanonicalJSON() throws {
        let model = try DeviceModel.load(revision: 4)
        XCTAssertEqual(model.modelKey, "iPhone17Pro")
        XCTAssertEqual(model.definitionRevision, 4)
        XCTAssertEqual(model.definitionNames.count, 23)
        XCTAssertTrue(model.definitionNames.contains("iPhone17Pro_11'''"))
        XCTAssertThrowsError(try DeviceModel.load(modelKey: "iphone17pro"))
        XCTAssertThrowsError(try DeviceModel.load(revision: 3))

        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<4 { root.deleteLastPathComponent() }
        let canonical = root.appendingPathComponent("swift/Sources/asDevice/Models/iPhone17Pro.r4.json")
        let bundled = try XCTUnwrap(Bundle.module.url(forResource: "iPhone17Pro.r4", withExtension: "json",
                                                       subdirectory: "Models"))
        XCTAssertEqual(try Data(contentsOf: canonical), try Data(contentsOf: bundled))
    }

    func testNominalFrameOriginsAndAxesMatchPythonAcrossOrientations() throws {
        // Independent expected offsets from the documented portrait model, in metres.
        let portrait: [String: SIMD3<Double>] = [
            "00": .zero, "01": .zero, "02": .zero, "03": SIMD3(0, 0, -0.00875),
            "04": SIMD3(-0.033285, 0.072365, 0), "11": SIMD3(0.021555, 0.041395, 0),
            "12": SIMD3(0.021555, 0.060635, 0), "13": SIMD3(-0.022105, 0.040845, 0),
            "14": SIMD3(0.000015, 0.067015, 0), "15": SIMD3(-0.022105, 0.061185, 0),
            "16": SIMD3(0.003565, 0.051015, 0)
        ]
        let model = try DeviceModel.load(revision: 4)
        for orientation in DisplayOrientation.allCases {
            let frames = try DeviceFrames(model: model, orientation: orientation)
            for (code, point) in portrait {
                let name = "iPhone17Pro_\(code)"
                let rearOrScreen = try frames.resolveFrame(name)
                let expected: SIMD3<Double>
                if code == "04" {
                    expected = orientation.isLandscape ? SIMD3(-0.072365, 0.033285, 0) : point
                } else {
                    switch orientation {
                    case .portrait: expected = point
                    case .portraitUpsideDown: expected = SIMD3(-point.x, -point.y, point.z)
                    case .landscapeLeft: expected = SIMD3(point.y, -point.x, point.z)
                    case .landscapeRight: expected = SIMD3(-point.y, point.x, point.z)
                    }
                }
                for i in 0..<3 {
                    XCTAssertEqual(rearOrScreen.originIn01M[i], expected[i], accuracy: 1e-12, "\(name) \(orientation)")
                }
                let direction = SIMD4<Double>(1, 2, 3, 0)
                let rotated: SIMD4<Double> = code == "02" ? SIMD4(1, -2, -3, 0)
                    : code == "03" ? SIMD4(-1, 2, -3, 0) : direction
                XCTAssertEqual(rearOrScreen.screenFromFrame * direction, rotated, "\(name) \(orientation)")
            }
        }
    }

    func testSharedWorldPoseAndOpticalCalibrationAreExplicit() throws {
        let nominal = try DeviceFrames(revision: 4)
        XCTAssertThrowsError(try nominal.transform(target: "11'''", source: "11'''")) {
            XCTAssertEqual($0 as? DeviceFrameError, .calibrationRequired("iPhone17Pro_11'''"))
        }
        XCTAssertThrowsError(try nominal.resolveFrame("13‴")) {
            XCTAssertEqual($0 as? DeviceFrameError, .undefinedFrame("iPhone17Pro_13'''"))
        }
        XCTAssertThrowsError(try nominal.resolveFrame("iPhone17ProMax_01"))

        var calibration = matrix_identity_double4x4
        calibration.columns.1.y = -1
        calibration.columns.2.z = -1
        calibration.columns.3 = SIMD4(0.01, 0.02, -0.00875, 1)
        var worldFromScreen = DisplayOrientation.landscapeLeft.portraitFromDisplay
        worldFromScreen.columns.3 = SIMD4(0.3, 0.2, 0.1, 1)
        let device = try DeviceFrames(revision: 4, transforms01FromFrame: ["iPhone17Pro_11‴": calibration])
        let worldFromOptical = try device.worldFromFrame("11'''", worldFrom01: worldFromScreen)
        let opticalPoint = SIMD4<Double>(0.1, 0.3, 0.7, 1)
        let expected = worldFromScreen * (calibration * opticalPoint)
        let actual = worldFromOptical * opticalPoint
        for i in 0..<4 { XCTAssertEqual(actual[i], expected[i], accuracy: 1e-12) }

        var reflection = matrix_identity_double4x4
        reflection.columns.2.z = -1
        XCTAssertThrowsError(try DeviceFrames(revision: 4, transforms01FromFrame: ["11'''": reflection]))
        XCTAssertThrowsError(try DeviceFrames(revision: 4, transforms01FromFrame: ["03": calibration]))
        XCTAssertThrowsError(try device.worldFromFrame("03", worldFrom01: reflection))
    }

    func testSessionAndAsymmetricViewportComposeThroughScreenFrame() throws {
        var screenFromSession = matrix_identity_double4x4
        screenFromSession.columns.3 = SIMD4(0.2, -0.1, 0.03, 1)
        let frames = try DeviceFrames(orientation: .landscapeRight, screenFromSession: screenFromSession,
                                      uiViewportNativeM: SIMD4(0.01, 0.02, 0.05, 0.10))
        let ui = try frames.resolveFrame("04")
        XCTAssertEqual(ui.originIn01M.x, -0.055005, accuracy: 1e-12)
        XCTAssertEqual(ui.originIn01M.y, 0.014075, accuracy: 1e-12)
        XCTAssertEqual(try XCTUnwrap(frames.uiCanvasSizeM).x, 0.08, accuracy: 1e-12)
        XCTAssertEqual(try XCTUnwrap(frames.uiCanvasSizeM).y, 0.04, accuracy: 1e-12)
        let sessionFromUI = try frames.transform(target: "00", source: "04")
        let screenFromUI = screenFromSession * sessionFromUI
        for i in 0..<4 {
            XCTAssertEqual(screenFromUI.columns.3[i], ui.screenFromFrame.columns.3[i], accuracy: 1e-12)
        }
        XCTAssertThrowsError(try DeviceFrames(uiViewportNativeM: SIMD4(0, 0, 0.07, 0.14)))
    }

    func testTrackingPoseAcceptsFloatRoundoffAndRejectsScaling() throws {
        let frames = try DeviceFrames(revision: 4)
        let c = Float(0.5.squareRoot())
        var worldFromScreen = simd_float4x4(columns: (SIMD4(c, c, 0, 0), SIMD4(-c, c, 0, 0),
                                                     SIMD4(0, 0, 1, 0), SIMD4(1, 2, 3, 1)))
        let worldFromRear = try frames.worldFromFrame("03", worldFrom01: worldFromScreen)
        XCTAssertEqual(worldFromRear.columns.0.x, -0.5.squareRoot(), accuracy: 1e-7)
        XCTAssertEqual(worldFromRear.columns.0.y, -0.5.squareRoot(), accuracy: 1e-7)
        for i in 0..<3 {
            for j in 0..<3 {
                XCTAssertEqual(simd_dot(worldFromRear[i], worldFromRear[j]), i == j ? 1 : 0, accuracy: 1e-12)
            }
        }
        XCTAssertEqual(worldFromRear.columns.3.z, 3 - 0.00875, accuracy: 1e-12)
        let widened = simd_double4x4(columns: (SIMD4<Double>(worldFromScreen.columns.0),
                                              SIMD4<Double>(worldFromScreen.columns.1),
                                              SIMD4<Double>(worldFromScreen.columns.2),
                                              SIMD4<Double>(worldFromScreen.columns.3)))
        let fromWidened = try frames.worldFromFrame("03", worldFrom01: widened)
        for i in 0..<4 { XCTAssertEqual(fromWidened[i], worldFromRear[i]) }
        worldFromScreen.columns.0 *= 1.001
        XCTAssertThrowsError(try frames.worldFromFrame("03", worldFrom01: worldFromScreen))
    }
}
