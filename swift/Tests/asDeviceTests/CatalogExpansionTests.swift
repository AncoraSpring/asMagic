import XCTest
import simd
@testable import asDevice

final class CatalogExpansionTests: XCTestCase {
    func testRoundedKeysAndHistoricalDiscoveryIdentifiers() throws {
        let key = "iPadProA12Z-13in"
        let model = try DeviceModel.load(modelKey: key)
        XCTAssertEqual(model.displayName, "iPad Pro 12.9-inch (A12Z Bionic)")
        XCTAssertEqual(model.chip, "A12Z Bionic")
        XCTAssertEqual(model.appleModelName, "iPad Pro 12.9-inch (4th generation)")
        let available = try XCTUnwrap(DeviceModel.availableModels.first { $0.modelKey == key })
        XCTAssertEqual(available.displayName, model.displayName)
        XCTAssertEqual(available.chip, model.chip)
        let descriptor = try DeviceDescriptor(deviceID: "ipad", modelKey: key,
            definitionRevision: 1, orientation: .landscapeLeft)
        let restored = try JSONDecoder().decode(DeviceDescriptor.self, from: JSONEncoder().encode(descriptor))
        XCTAssertEqual(restored, descriptor)
        let current = try restored.makeFrames()
        XCTAssertEqual(try current.resolveFrame("\(key)_00").canonicalName, "\(key)_00")
        for oldKey in ["iPadPro129Gen4", "iPadPro129A12Z"] {
            XCTAssertFalse(DeviceModel.availableModels.contains { $0.modelKey == oldKey })
            let oldDescriptor = try DeviceDescriptor(deviceID: "saved-ipad", modelKey: oldKey,
                definitionRevision: 1, orientation: .landscapeLeft)
            let legacy = try oldDescriptor.makeFrames()
            XCTAssertEqual(legacy.model.modelKey, oldKey)
            XCTAssertEqual(try legacy.transform(target: "01", source: "\(oldKey)_11"),
                           try current.transform(target: "01", source: "\(key)_11"))
        }
        XCTAssertThrowsError(try DeviceDescriptor(deviceID: "ipad", modelKey: "iPadProM2-12.9in",
            definitionRevision: 1, orientation: .landscapeLeft))
    }

    private struct Fixture: Decodable {
        let cases: [Case]
        struct Case: Decodable {
            let model_key: String
            let revision: Int
            let orientation: DisplayOrientation
            let code: String
            let rows: [[Double]]?
            let status: String?
        }
    }

    func testAllCatalogMatricesAndPendingRolesMatchPython() throws {
        XCTAssertEqual(DeviceModel.availableModels.count, 30)
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<4 { root.deleteLastPathComponent() }
        let path = root.appendingPathComponent("schema/catalog-conformance.json")
        let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: path))
        var framesByKey: [String: DeviceFrames] = [:]
        for sample in fixture.cases {
            let cacheKey = sample.model_key + sample.orientation.rawValue
            if framesByKey[cacheKey] == nil {
                framesByKey[cacheKey] = try DeviceFrames(modelKey: sample.model_key, orientation: sample.orientation)
            }
            let frames = try XCTUnwrap(framesByKey[cacheKey])
            XCTAssertEqual(frames.model.definitionRevision, sample.revision)
            if let rows = sample.rows {
                let matrix = try frames.transform(target: "01", source: sample.code)
                for row in 0..<4 {
                    for column in 0..<4 {
                        XCTAssertEqual(matrix[column][row], rows[row][column], accuracy: 1e-11,
                            "\(cacheKey) \(sample.code) [\(row),\(column)]")
                    }
                }
            } else {
                XCTAssertEqual(sample.status, "undefined")
                XCTAssertThrowsError(try frames.resolveFrame(sample.code)) { error in
                    XCTAssertEqual(error as? DeviceFrameError, .undefinedFrame(sample.model_key + "_" + sample.code))
                }
            }
        }
    }

    func testModelQueriesDistinguishPendingAndAbsentHardware() throws {
        let model = try DeviceModel.load(modelKey: "iPadProM5-13in")
        XCTAssertEqual(model.definitionRevision, 1)
        XCTAssertEqual(model.dimensions.widthM, 0.21553, accuracy: 1e-12)
        XCTAssertEqual(model.dimensions.bodyThicknessM, 0.005125, accuracy: 1e-12)
        let lidar = try model.frameInfo("13")
        XCTAssertFalse(lidar.isDefined)
        XCTAssertEqual(lidar.originInPortrait01XYM, SIMD2(0.09374, 0.11474))
        XCTAssertNil(lidar.originInPortrait01M)
        XCTAssertThrowsError(try model.frameInfo("12"))
        let front = try model.frameInfo("14")
        XCTAssertTrue(front.isDefined)
        let origin = try XCTUnwrap(front.originInPortrait01M)
        XCTAssertEqual(origin.x, 0.103055, accuracy: 1e-12)
        XCTAssertEqual(origin.y, 0.00865, accuracy: 1e-12)
        let old = try DeviceFrames(modelKey: "iPadProA9X-10in")
        XCTAssertNil(old.uiCanvasSizeM)
        XCTAssertEqual(try old.resolveFrame("01").originIn01M, .zero)
        XCTAssertThrowsError(try old.pixelToFrame(SIMD2(0, 0), canvasSizePx: SIMD2(1668, 2388)))
    }
}
