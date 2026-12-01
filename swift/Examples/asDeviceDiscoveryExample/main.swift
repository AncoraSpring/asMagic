import asDevice
import Foundation
import simd

// Discovery carries identity and geometry metadata through the app's existing transport.
let referenceDevice = try DeviceDescriptor(
    deviceID: "phone-1", modelKey: "iPhone17Pro", definitionRevision: 5,
    orientation: .landscapeLeft
)
let peerDevice = try DeviceDescriptor(
    deviceID: "phone-2", modelKey: "iPhone17Pro", definitionRevision: 5,
    orientation: .landscapeLeft
)
let announcement = try JSONEncoder().encode(peerDevice)
let discovered = try JSONDecoder().decode(DeviceDescriptor.self, from: announcement)
let frames = try discovered.makeFrames()
let referenceFromMain = try frames.rigidTransform(target: .reference, source: .mainCamera)
print("Main cover in 01 (m):", referenceFromMain.translationM)
print("01 from main matrix rows:", referenceFromMain.rows)

let markerCentre = try frames.pixelToFrame(SIMD2(1311, 603), canvasSizePx: SIMD2(2622, 1206))
print("Marker centre in 01 (m):", markerCentre)

// Synthetic observations, aligned to one tracking space and timestamp.
let referenceSample = try DevicePoseSample(
    descriptor: referenceDevice, trackingSpaceID: "lab-tracking", timestampSeconds: 10,
    trackingFrom01: RigidTransform(translationM: SIMD3(0.2, 0.1, 0.5))
)
let peerSample = try DevicePoseSample(
    descriptor: discovered, trackingSpaceID: "lab-tracking", timestampSeconds: 10,
    trackingFrom01: RigidTransform(translationM: SIMD3(0.6, 0.3, 0.5))
)
var world = try DeviceWorld(worldID: "lab-world", reference: referenceSample, mode: .worldFixed)
try world.setDevice(peerSample)
print("Peer 01 in world (m):", try world.position(deviceID: "phone-2"))
print("Peer main in world (m):", try world.position(deviceID: "phone-2", frame: .mainCamera))

let first01 = try world.frame(deviceID: "phone-1")
let secondMain = try world.frame(deviceID: "phone-2", code: .mainCamera)
let first01FromSecondMain = try world.transform(target: first01, source: secondMain)
print("Peer main in phone-1 01 (m):", first01FromSecondMain.applyPoint(.zero))

let changed = try peerSample.reoriented(to: .landscapeRight)
try world.setDevice(changed)
print("Same physical cover after UI reorientation (m):", try world.position(deviceID: "phone-2", frame: .mainCamera))

// A validated pose JSON can be recorded or sent to Python with row-ordered matrices.
if let flag = CommandLine.arguments.firstIndex(of: "--export-pose"), flag + 1 < CommandLine.arguments.count {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
    try encoder.encode(peerSample).write(to: URL(fileURLWithPath: CommandLine.arguments[flag + 1]))
}
