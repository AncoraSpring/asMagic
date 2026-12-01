import Foundation
import simd

/// A measured/tracked 01 pose. All devices in a tracking space use the same axes,
/// origin and session timeline. Coordinate computation does not estimate a pose.
public struct DevicePoseSample: Codable, Equatable, Sendable {
    public let schemaVersion: String
    public let unit: String
    public let descriptor: DeviceDescriptor
    public let trackingSpaceID: String
    public let timestampSeconds: Double
    public let trackingFrom01: RigidTransform

    public init(descriptor: DeviceDescriptor, trackingSpaceID: String, timestampSeconds: Double,
                trackingFrom01: RigidTransform) throws {
        guard !trackingSpaceID.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw DeviceSpaceError.invalidTrackingSpace
        }
        guard timestampSeconds.isFinite, timestampSeconds >= 0 else { throw DeviceSpaceError.invalidTimestamp }
        schemaVersion = "0.1"
        unit = "m"
        self.descriptor = descriptor
        self.trackingSpaceID = trackingSpaceID
        self.timestampSeconds = timestampSeconds
        self.trackingFrom01 = trackingFrom01
    }

    /// Re-express the same physical observation using another display-oriented 01 basis.
    /// The timestamp and physical body pose stay fixed.
    public func reoriented(to orientation: DisplayOrientation) throws -> DevicePoseSample {
        let oldFromNew = try RigidTransform(simd_inverse(descriptor.orientation.portraitFromDisplay)
                                            * orientation.portraitFromDisplay)
        return try DevicePoseSample(descriptor: descriptor.withOrientation(orientation),
                                    trackingSpaceID: trackingSpaceID, timestampSeconds: timestampSeconds,
                                    trackingFrom01: trackingFrom01 * oldFromNew)
    }

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version", unit, descriptor, trackingSpaceID = "tracking_space_id"
        case timestampSeconds = "timestamp_seconds", trackingFrom01 = "tracking_from_01"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        guard try c.decode(String.self, forKey: .schemaVersion) == "0.1",
              try c.decode(String.self, forKey: .unit) == "m" else { throw DeviceSpaceError.unsupportedSchema }
        try self.init(descriptor: c.decode(DeviceDescriptor.self, forKey: .descriptor),
                      trackingSpaceID: c.decode(String.self, forKey: .trackingSpaceID),
                      timestampSeconds: c.decode(Double.self, forKey: .timestampSeconds),
                      trackingFrom01: c.decode(RigidTransform.self, forKey: .trackingFrom01))
    }
}
