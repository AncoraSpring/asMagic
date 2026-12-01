import asDevice
import simd

let frames = try DeviceFrames(modelKey: "iPhone17Pro", orientation: .landscapeLeft)
let screenFromMain = try frames.transform(target: "iPhone17Pro_01", source: "iPhone17Pro_11")
let mainOriginInScreen = screenFromMain * SIMD4<Double>(0, 0, 0, 1)
print("Main-camera origin in screen frame (m): \(mainOriginInScreen.x), \(mainOriginInScreen.y), \(mainOriginInScreen.z)")

func mainPoseInReferenceWorld(
    trackingFromReferenceAtInitialization: simd_double4x4,
    trackingFromPhone01: simd_double4x4
) throws -> simd_double4x4 {
    let worldFromPhone01 = simd_inverse(trackingFromReferenceAtInitialization) * trackingFromPhone01
    return try frames.worldFromFrame("iPhone17Pro_11", worldFrom01: worldFromPhone01)
}

// Synthetic poses expressed in one shared, aligned tracking coordinate system.
var trackingFromReferenceAtInitialization = matrix_identity_double4x4
trackingFromReferenceAtInitialization.columns.3 = SIMD4(0.5, 0.25, 0.125, 1)
var trackingFromPhone01 = matrix_identity_double4x4
trackingFromPhone01.columns.3 = SIMD4(0.75, 0.25, 0.125, 1)

let worldFromMain = try mainPoseInReferenceWorld(
    trackingFromReferenceAtInitialization: trackingFromReferenceAtInitialization,
    trackingFromPhone01: trackingFromPhone01
)
let mainOriginInWorld = worldFromMain * SIMD4<Double>(0, 0, 0, 1)
print("Main-camera origin in fixed reference world (m): \(mainOriginInWorld.x), \(mainOriginInWorld.y), \(mainOriginInWorld.z)")
