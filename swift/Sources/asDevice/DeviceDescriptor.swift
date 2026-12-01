import Foundation

public enum DeviceSpaceError: Error, Equatable, LocalizedError {
    case invalidDescriptor
    case unsupportedSchema
    case invalidTimestamp
    case invalidTrackingSpace
    case trackingSpaceMismatch(expected: String, actual: String)
    case staleSample(String)
    case deviceDefinitionChanged(String)
    case unknownDevice(String)
    case cannotRemoveReference
    case unsynchronizedSamples
    case invalidTimeTolerance

    public var errorDescription: String? {
        switch self {
        case .invalidDescriptor: return "Use a nonempty device ID without a colon, a model key and a positive revision."
        case .unsupportedSchema: return "Use schema_version 0.1 and metre units."
        case .invalidTimestamp: return "Timestamp must be finite, nonnegative seconds on the shared session timeline."
        case .invalidTrackingSpace: return "Tracking space ID must be nonempty."
        case let .trackingSpaceMismatch(expected, actual): return "Tracking space \(actual) differs from \(expected)."
        case let .staleSample(id): return "Sample for \(id) predates its stored pose."
        case let .deviceDefinitionChanged(id): return "Model or definition revision changed for \(id); register a new instance."
        case let .unknownDevice(id): return "Device \(id) has no registered pose."
        case .cannotRemoveReference: return "Create a new world to replace its reference device."
        case .unsynchronizedSamples: return "Device sample times exceed the allowed difference."
        case .invalidTimeTolerance: return "Time tolerance must be finite and nonnegative."
        }
    }
}

/// Discovery metadata for a physical instance. Geometry is resolved only by `makeFrames()`.
/// Preserve device ID, model key and definition revision throughout an instance's session.
public struct DeviceDescriptor: Codable, Equatable, Sendable {
    public let schemaVersion: String
    public let deviceID: String
    public let modelKey: String
    public let definitionRevision: Int
    public let orientation: DisplayOrientation
    /// Optional `(left, top, right, bottom)` in native portrait body coordinates, metres.
    public let uiViewportNativeM: SIMD4<Double>?

    public init(deviceID: String, modelKey: String, definitionRevision: Int,
                orientation: DisplayOrientation, uiViewportNativeM: SIMD4<Double>? = nil) throws {
        guard Self.validID(deviceID), !modelKey.isEmpty,
              modelKey.range(of: "^[A-Za-z][A-Za-z0-9]*(?:-[1-9][0-9]*in)?$", options: .regularExpression) == modelKey.startIndex..<modelKey.endIndex,
              definitionRevision > 0 else { throw DeviceSpaceError.invalidDescriptor }
        if let bounds = uiViewportNativeM {
            guard (0..<4).allSatisfy({ bounds[$0].isFinite }), bounds.x >= 0, bounds.y >= 0,
                  bounds.z > bounds.x, bounds.w > bounds.y else { throw DeviceFrameError.invalidViewport }
        }
        schemaVersion = "0.1"
        self.deviceID = deviceID
        self.modelKey = modelKey
        self.definitionRevision = definitionRevision
        self.orientation = orientation
        self.uiViewportNativeM = uiViewportNativeM
    }

    /// Validate model availability, revision and viewport against the bundled nominal geometry.
    public func makeFrames() throws -> DeviceFrames {
        try DeviceFrames(modelKey: modelKey, orientation: orientation, revision: definitionRevision,
                         uiViewportNativeM: uiViewportNativeM)
    }

    public func withOrientation(_ orientation: DisplayOrientation) throws -> DeviceDescriptor {
        try DeviceDescriptor(deviceID: deviceID, modelKey: modelKey, definitionRevision: definitionRevision,
                             orientation: orientation, uiViewportNativeM: uiViewportNativeM)
    }

    static func validID(_ id: String) -> Bool {
        !id.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !id.contains(":")
    }

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version", deviceID = "device_id", modelKey = "model_key"
        case definitionRevision = "definition_revision", orientation, uiViewportNativeM = "ui_viewport_native_m"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        guard try c.decode(String.self, forKey: .schemaVersion) == "0.1" else {
            throw DeviceSpaceError.unsupportedSchema
        }
        try self.init(deviceID: c.decode(String.self, forKey: .deviceID),
                      modelKey: c.decode(String.self, forKey: .modelKey),
                      definitionRevision: c.decode(Int.self, forKey: .definitionRevision),
                      orientation: c.decode(DisplayOrientation.self, forKey: .orientation),
                      uiViewportNativeM: c.decodeIfPresent(SIMD4<Double>.self, forKey: .uiViewportNativeM))
    }
}
