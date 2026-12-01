import RealityKit
import simd

/// A closed shaft and compact cone, with the local +Y axis as its centerline.
enum ArrowMesh {
    static let shaftLength: Float = 3.2
    static let shaftRadius: Float = 0.18
    static let headRadius: Float = 0.4
    static let headHeight: Float = 0.8
    static let length: Float = 4

    static func descriptor(segments: Int = 64) -> MeshDescriptor {
        precondition(segments >= 3)
        var positions: [SIMD3<Float>] = []
        var normals: [SIMD3<Float>] = []
        var indices: [UInt32] = []

        func vertex(_ point: SIMD3<Float>, _ normal: SIMD3<Float>) -> UInt32 {
            let index = UInt32(positions.count)
            positions.append(point)
            normals.append(normal)
            return index
        }

        for segment in 0..<segments {
            let a = 2 * Float.pi * Float(segment) / Float(segments)
            let b = 2 * Float.pi * Float(segment + 1) / Float(segments)
            let radialA = SIMD3<Float>(cos(a), 0, sin(a))
            let radialB = SIMD3<Float>(cos(b), 0, sin(b))
            let base = SIMD3<Float>(0, shaftLength, 0)
            let tip = SIMD3<Float>(0, length, 0)

            let lowerA = vertex(radialA * shaftRadius, radialA)
            let upperA = vertex(base + radialA * shaftRadius, radialA)
            let upperB = vertex(base + radialB * shaftRadius, radialB)
            let lowerB = vertex(radialB * shaftRadius, radialB)
            indices += [lowerA, upperA, upperB, lowerA, upperB, lowerB]

            // Flat annular underside of the cone, surrounding the shaft.
            let down = SIMD3<Float>(0, -1, 0)
            let innerA = vertex(base + radialA * shaftRadius, down)
            let outerA = vertex(base + radialA * headRadius, down)
            let outerB = vertex(base + radialB * headRadius, down)
            let innerB = vertex(base + radialB * shaftRadius, down)
            indices += [innerA, outerA, outerB, innerA, outerB, innerB]

            let slope = SIMD3<Float>(0, headRadius / headHeight, 0)
            let coneA = vertex(base + radialA * headRadius, simd_normalize(radialA + slope))
            let coneTip = vertex(tip, simd_normalize(radialA + radialB + 2 * slope))
            let coneB = vertex(base + radialB * headRadius, simd_normalize(radialB + slope))
            indices += [coneA, coneTip, coneB]

            let center = vertex(.zero, down)
            let bottomA = vertex(radialA * shaftRadius, down)
            let bottomB = vertex(radialB * shaftRadius, down)
            indices += [center, bottomA, bottomB]
        }

        var descriptor = MeshDescriptor(name: "asTriad.arrow")
        descriptor.positions = MeshBuffers.Positions(positions)
        descriptor.normals = MeshBuffers.Normals(normals)
        descriptor.primitives = .triangles(indices)
        return descriptor
    }
}
