import Foundation
import simd

/// Names use UIInterfaceOrientation semantics, not UIDeviceOrientation.
public enum DisplayOrientation: String, Codable, CaseIterable, Sendable {
    case portrait
    case portraitUpsideDown = "portrait_upside_down"
    case landscapeLeft = "landscape_left"
    case landscapeRight = "landscape_right"

    public var isLandscape: Bool { self == .landscapeLeft || self == .landscapeRight }

    public var title: String {
        switch self {
        case .portrait: return "竖屏"
        case .portraitUpsideDown: return "倒置竖屏"
        case .landscapeLeft: return "横屏 · 顶部朝右"
        case .landscapeRight: return "横屏 · 顶部朝左"
        }
    }

    /// T_portrait_from_display, with column vectors and physical portrait dimensions.
    public var portraitFromDisplay: simd_double4x4 {
        let c: Double
        let s: Double
        switch self {
        case .portrait: (c, s) = (1, 0)
        case .portraitUpsideDown: (c, s) = (-1, 0)
        case .landscapeLeft: (c, s) = (0, 1)
        case .landscapeRight: (c, s) = (0, -1)
        }
        return simd_double4x4(columns: (
            SIMD4(c, s, 0, 0), SIMD4(-s, c, 0, 0),
            SIMD4(0, 0, 1, 0), SIMD4(0, 0, 0, 1)
        ))
    }
}

public enum MeasurementStatus: String, Codable, CaseIterable, Sendable {
    case illustrative, nominal, measured

    public var title: String {
        switch self {
        case .illustrative: return "示意尺寸 · 未测量"
        case .nominal: return "标称尺寸"
        case .measured: return "机械测量尺寸"
        }
    }
}

public enum ProfileError: Error, LocalizedError {
    case invalidDimensions, invalidIdentity, unsupportedSchema

    public var errorDescription: String? {
        switch self {
        case .invalidDimensions: return "宽、高、屏幕至背面距离必须是有限的正数。"
        case .invalidIdentity: return "设备编号与型号不能为空，设备编号不能包含冒号。"
        case .unsupportedSchema: return "仅支持 schema_version 0.1 与米制单位 m。"
        }
    }
}

public struct DeviceProfile: Codable, Equatable, Sendable {
    public let schemaVersion: String
    public let unit: String
    public var deviceID: String
    public var model: String
    public var widthM: Double
    public var heightM: Double
    public var screenToBackM: Double
    public var orientation: DisplayOrientation
    public var measurementStatus: MeasurementStatus

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version", unit, deviceID = "device_id", model
        case widthM = "width_m", heightM = "height_m", screenToBackM = "screen_to_back_m"
        case orientation, measurementStatus = "measurement_status"
    }

    public init(deviceID: String, model: String, widthM: Double, heightM: Double,
                screenToBackM: Double, orientation: DisplayOrientation = .landscapeLeft,
                measurementStatus: MeasurementStatus = .illustrative) throws {
        schemaVersion = "0.1"
        unit = "m"
        self.deviceID = deviceID
        self.model = model
        self.widthM = widthM
        self.heightM = heightM
        self.screenToBackM = screenToBackM
        self.orientation = orientation
        self.measurementStatus = measurementStatus
        try validate()
    }

    public func validate() throws {
        guard schemaVersion == "0.1", unit == "m" else { throw ProfileError.unsupportedSchema }
        guard !deviceID.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, !deviceID.contains(":"),
              !model.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw ProfileError.invalidIdentity
        }
        guard [widthM, heightM, screenToBackM].allSatisfy({ $0.isFinite && $0 > 0 }) else {
            throw ProfileError.invalidDimensions
        }
    }

    public static var illustrative: DeviceProfile {
        // A generic rectangle, deliberately not a manufacturer's device specification.
        // The literal constants satisfy the validation above.
        try! DeviceProfile(deviceID: "device-1", model: "未指定型号（示意）",
                           widthM: 0.072, heightM: 0.148, screenToBackM: 0.008)
    }

    public var displayWidthM: Double { orientation.isLandscape ? heightM : widthM }
    public var displayHeightM: Double { orientation.isLandscape ? widthM : heightM }

    /// Returns the transform from the named frame into display-relative frame 01.
    public func screenTransform(frame: String) -> simd_double4x4? {
        var transform = matrix_identity_double4x4
        switch frame {
        case "00", "01": break // 00 is device-local; never an implicit multi-device registration.
        case "02":
            transform.columns.1.y = -1
            transform.columns.2.z = -1
        case "03":
            // From the rear, viewer-right reverses X and the outward normal reverses Z.
            transform.columns.0.x = -1
            transform.columns.2.z = -1
            transform.columns.3.z = -screenToBackM
        case "04":
            transform.columns.3.x = -displayWidthM / 2
            transform.columns.3.y = displayHeightM / 2
        default: return nil // Unknown camera extrinsics are never identity transforms.
        }
        return transform
    }

    public func jsonData() throws -> Data {
        try validate()
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return try encoder.encode(self)
    }

    public static func decode(_ data: Data) throws -> DeviceProfile {
        let profile = try JSONDecoder().decode(DeviceProfile.self, from: data)
        try profile.validate()
        return profile
    }
}
