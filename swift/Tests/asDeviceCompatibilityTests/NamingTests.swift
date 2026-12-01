import XCTest
import asDevice
import AsDeviceCore

final class NamingTests: XCTestCase {
    func testCompatibilityModuleUsesCanonicalTypesAndGeometry() throws {
        let canonical = try asDevice.DeviceFrames(revision: 5)
        let previous: AsDeviceCore.DeviceFrames = canonical
        let pose: AsDeviceCore.RigidTransform = try previous.rigidTransform(target: .reference, source: .mainCamera)
        XCTAssertEqual(pose.translationM, SIMD3(0.041395, -0.021555, -0.01318))
        let descriptor: AsDeviceCore.DeviceDescriptor = try asDevice.DeviceDescriptor(
            deviceID: "phone-1", modelKey: "iPhone17Pro", definitionRevision: 5, orientation: .landscapeLeft
        )
        let sample: AsDeviceCore.DevicePoseSample = try asDevice.DevicePoseSample(
            descriptor: descriptor, trackingSpaceID: "lab", timestampSeconds: 1, trackingFrom01: .identity
        )
        let world: AsDeviceCore.DeviceWorld = try asDevice.DeviceWorld(worldID: "lab", reference: sample)
        XCTAssertEqual(try world.position(deviceID: "phone-1", frame: .mainCamera), pose.translationM)
    }
}
