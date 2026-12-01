import Foundation

public enum DeviceWorldMode: String, Codable, Sendable {
    /// Reference 01 at initialization stays fixed as the world origin.
    case worldFixed = "world_fixed"
    /// World follows the reference device's current 01, including its display basis.
    case referenceFollowing = "reference_following"
}

/// A typed frame instance; two phones of the same model retain separate identities.
public struct DeviceFrameReference: Hashable, Sendable {
    public let deviceID: String
    public let definitionName: String
    public var identifier: String { "\(deviceID):\(definitionName)" }

    // Only a world with this registered device can construct the reference.
    init(deviceID: String, definitionName: String) {
        self.deviceID = deviceID
        self.definitionName = definitionName
    }
}

/// Value-semantic spatial snapshot. Own it in your app's actor or serial state store.
/// Pose samples share one tracking space and timeline. Updates never infer registration.
public struct DeviceWorld: Sendable {
    public let worldID: String
    public let referenceDeviceID: String
    public let mode: DeviceWorldMode
    public let trackingSpaceID: String
    public private(set) var trackingFromWorld: RigidTransform
    private var devices: [String: Entry]

    private struct Entry: Sendable {
        let sample: DevicePoseSample
        let frames: DeviceFrames
    }

    public init(worldID: String, reference: DevicePoseSample, mode: DeviceWorldMode = .worldFixed) throws {
        guard DeviceDescriptor.validID(worldID) else { throw DeviceSpaceError.invalidDescriptor }
        let frames = try reference.descriptor.makeFrames()
        self.worldID = worldID
        referenceDeviceID = reference.descriptor.deviceID
        self.mode = mode
        trackingSpaceID = reference.trackingSpaceID
        trackingFromWorld = reference.trackingFrom01
        devices = [reference.descriptor.deviceID: Entry(sample: reference, frames: frames)]
    }

    public var deviceIDs: [String] { devices.keys.sorted() }

    /// Add or update a supplied pose. Unknown models, wrong tracking spaces and older samples throw.
    /// A device ID retains its model and revision; orientation and viewport can change per sample.
    public mutating func setDevice(_ sample: DevicePoseSample) throws {
        guard sample.trackingSpaceID == trackingSpaceID else {
            throw DeviceSpaceError.trackingSpaceMismatch(expected: trackingSpaceID, actual: sample.trackingSpaceID)
        }
        let id = sample.descriptor.deviceID
        if let old = devices[id]?.sample {
            guard old.descriptor.modelKey == sample.descriptor.modelKey,
                  old.descriptor.definitionRevision == sample.descriptor.definitionRevision else {
                throw DeviceSpaceError.deviceDefinitionChanged(id)
            }
            guard sample.timestampSeconds >= old.timestampSeconds else { throw DeviceSpaceError.staleSample(id) }
        }
        let frames = try sample.descriptor.makeFrames()
        devices[id] = Entry(sample: sample, frames: frames)
        if id == referenceDeviceID, mode == .referenceFollowing { trackingFromWorld = sample.trackingFrom01 }
    }

    public mutating func removeDevice(_ deviceID: String) throws {
        guard deviceID != referenceDeviceID else { throw DeviceSpaceError.cannotRemoveReference }
        guard devices.removeValue(forKey: deviceID) != nil else { throw DeviceSpaceError.unknownDevice(deviceID) }
    }

    public func poseSample(deviceID: String) throws -> DevicePoseSample { try entry(deviceID).sample }

    public func frame(deviceID: String, code: DeviceFrameCode = .reference) throws -> DeviceFrameReference {
        let resolved = try entry(deviceID).frames.resolveFrame(code)
        return DeviceFrameReference(deviceID: deviceID, definitionName: resolved.canonicalName)
    }

    /// Requested frame's pose in this world. Check sample time with `poseSample(deviceID:)` for freshness.
    public func worldFromFrame(deviceID: String, frame: DeviceFrameCode = .reference) throws -> RigidTransform {
        let device = try entry(deviceID)
        let local = try device.frames.rigidTransform(target: .reference, source: frame)
        return trackingFromWorld.inverse * device.sample.trackingFrom01 * local
    }

    public func position(deviceID: String, frame: DeviceFrameCode = .reference) throws -> SIMD3<Double> {
        try worldFromFrame(deviceID: deviceID, frame: frame).translationM
    }

    /// Source-to-target conversion with a maximum difference between sample timestamps.
    public func transform(target: DeviceFrameReference, source: DeviceFrameReference,
                          maximumTimeSkewSeconds: Double = 0.05) throws -> RigidTransform {
        guard maximumTimeSkewSeconds.isFinite, maximumTimeSkewSeconds >= 0 else {
            throw DeviceSpaceError.invalidTimeTolerance
        }
        let targetDevice = try entry(target.deviceID)
        let sourceDevice = try entry(source.deviceID)
        guard abs(targetDevice.sample.timestampSeconds - sourceDevice.sample.timestampSeconds)
                <= maximumTimeSkewSeconds else { throw DeviceSpaceError.unsynchronizedSamples }
        let trackingFromTarget = try targetDevice.sample.trackingFrom01
            * RigidTransform(targetDevice.frames.transform(target: "01", source: target.definitionName))
        let trackingFromSource = try sourceDevice.sample.trackingFrom01
            * RigidTransform(sourceDevice.frames.transform(target: "01", source: source.definitionName))
        return trackingFromTarget.inverse * trackingFromSource
    }

    private func entry(_ deviceID: String) throws -> Entry {
        guard let device = devices[deviceID] else { throw DeviceSpaceError.unknownDevice(deviceID) }
        return device
    }
}
