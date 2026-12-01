import Foundation
import simd

/// Right-handed rigid transform. Column vectors; translation in metres.
/// JSON stores four matrix rows. SIMD storage remains column-major.
public struct RigidTransform: Codable, Equatable, Sendable {
    public let matrix: simd_double4x4
    public static let identity = RigidTransform(unchecked: matrix_identity_double4x4)

    public init(_ matrix: simd_double4x4) throws {
        self.matrix = try DeviceFrames.normalizedExternalPose(matrix, name: "RigidTransform")
    }

    public init(_ matrix: simd_float4x4) throws {
        try self.init(simd_double4x4(columns: (
            SIMD4<Double>(matrix.columns.0), SIMD4<Double>(matrix.columns.1),
            SIMD4<Double>(matrix.columns.2), SIMD4<Double>(matrix.columns.3)
        )))
    }

    public init(translationM: SIMD3<Double>) throws {
        var matrix = matrix_identity_double4x4
        matrix.columns.3 = SIMD4(translationM, 1)
        try self.init(matrix)
    }

    public init(rows: [[Double]]) throws {
        guard rows.count == 4, rows.allSatisfy({ $0.count == 4 }) else {
            throw DeviceFrameError.invalidRigidTransform("RigidTransform rows")
        }
        try self.init(simd_double4x4(columns: (
            SIMD4(rows[0][0], rows[1][0], rows[2][0], rows[3][0]),
            SIMD4(rows[0][1], rows[1][1], rows[2][1], rows[3][1]),
            SIMD4(rows[0][2], rows[1][2], rows[2][2], rows[3][2]),
            SIMD4(rows[0][3], rows[1][3], rows[2][3], rows[3][3])
        )))
    }

    private init(unchecked matrix: simd_double4x4) { self.matrix = matrix }

    public var translationM: SIMD3<Double> {
        SIMD3(matrix.columns.3.x, matrix.columns.3.y, matrix.columns.3.z)
    }

    public var rows: [[Double]] { (0..<4).map { row in (0..<4).map { matrix[$0][row] } } }

    /// Convert to Apple tracking/rendering precision at the integration boundary.
    public var floatMatrix: simd_float4x4 {
        simd_float4x4(columns: (SIMD4<Float>(matrix.columns.0), SIMD4<Float>(matrix.columns.1),
                               SIMD4<Float>(matrix.columns.2), SIMD4<Float>(matrix.columns.3)))
    }

    public var inverse: RigidTransform {
        let rotation = simd_double3x3(
            SIMD3(matrix.columns.0.x, matrix.columns.0.y, matrix.columns.0.z),
            SIMD3(matrix.columns.1.x, matrix.columns.1.y, matrix.columns.1.z),
            SIMD3(matrix.columns.2.x, matrix.columns.2.y, matrix.columns.2.z)
        ).transpose
        return RigidTransform(unchecked: simd_double4x4(columns: (
            SIMD4(rotation.columns.0, 0), SIMD4(rotation.columns.1, 0),
            SIMD4(rotation.columns.2, 0), SIMD4(-(rotation * translationM), 1)
        )))
    }

    /// `targetFromIntermediate * intermediateFromSource` gives `targetFromSource`.
    public static func * (lhs: RigidTransform, rhs: RigidTransform) -> RigidTransform {
        RigidTransform(unchecked: lhs.matrix * rhs.matrix)
    }

    public func applyPoint(_ pointM: SIMD3<Double>) -> SIMD3<Double> {
        let result = matrix * SIMD4(pointM, 1)
        return SIMD3(result.x, result.y, result.z)
    }

    public func applyDirection(_ direction: SIMD3<Double>) -> SIMD3<Double> {
        let result = matrix * SIMD4(direction, 0)
        return SIMD3(result.x, result.y, result.z)
    }

    public init(from decoder: Decoder) throws {
        try self.init(rows: decoder.singleValueContainer().decode([[Double]].self))
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(rows)
    }

    public static func == (lhs: RigidTransform, rhs: RigidTransform) -> Bool { lhs.matrix == rhs.matrix }
}
