import Foundation
import simd

public enum DeviceFrameError: Error, Equatable, LocalizedError {
    case unknownModel(String, revision: Int)
    case invalidModelData(String)
    case unknownFrame(String)
    case undefinedFrame(String)
    case calibrationRequired(String)
    case invalidCalibrationFrame(String)
    case duplicateCalibration(String)
    case invalidRigidTransform(String)
    case invalidViewport
    case pointOutsideUIPlane

    public var errorDescription: String? {
        switch self {
        case let .unknownModel(model, revision): return "Model \(model) revision \(revision) is not bundled."
        case let .invalidModelData(reason): return reason
        case let .unknownFrame(frame): return "Frame \(frame) is not registered for this model and revision."
        case let .undefinedFrame(frame): return "Frame \(frame) has no assigned geometry."
        case let .calibrationRequired(frame): return "Frame \(frame) requires a calibrated transform to frame 01."
        case let .invalidCalibrationFrame(frame): return "Frame \(frame) does not accept a calibration override."
        case let .duplicateCalibration(frame): return "Frame \(frame) has more than one calibration override."
        case let .invalidRigidTransform(name): return "\(name) must be a finite rigid transform with determinant +1."
        case .invalidViewport: return "UI viewport must be a nonempty rectangle inside the active display."
        case .pointOutsideUIPlane: return "Point must lie on the UI canvas plane."
        }
    }
}

/// A model frame resolved for one displayed orientation. All positions are in metres.
public struct ResolvedDeviceFrame: Sendable {
    public let canonicalName: String
    public let orientation: DisplayOrientation
    public let definitionRevision: Int
    /// The column-vector transform from this frame to frame 01 of the same model and orientation.
    public let screenFromFrame: simd_double4x4
    public var originIn01M: SIMD3<Double> { screenFromFrame.columns.3.xyz }
}

/// Device-local transforms for a registered model. Use a measured or tracked `worldFrom01` for world coordinates.
public struct DeviceFrames: Sendable {
    // World and calibration matrices may originate in single-precision Apple tracking APIs.
    private static let externalRotationTolerance = 1e-6
    public let model: DeviceModel
    public let orientation: DisplayOrientation
    public let uiCanvasSizeM: SIMD2<Double>?
    private let screenFromSession: simd_double4x4
    private let calibratedScreenTransforms: [String: simd_double4x4]
    private let displayFromPortrait: simd_double4x4
    private let uiOriginInScreenM: SIMD3<Double>?

    public init(modelKey: String = "iPhone17Pro", orientation: DisplayOrientation? = nil, revision: Int? = nil,
                screenFromSession: simd_double4x4 = matrix_identity_double4x4,
                transforms01FromFrame: [String: simd_double4x4] = [:],
                uiViewportNativeM: SIMD4<Double>? = nil) throws {
        try self.init(model: DeviceModel.load(modelKey: modelKey, revision: revision), orientation: orientation,
                      screenFromSession: screenFromSession, transforms01FromFrame: transforms01FromFrame,
                      uiViewportNativeM: uiViewportNativeM)
    }

    /// Reuse a loaded model when resolving multiple orientations. The viewport, if provided, is
    /// `(left, top, right, bottom)` from the native portrait body corner in metres.
    /// Session and calibration poses use the chosen display orientation's frame 01.
    public init(model: DeviceModel, orientation: DisplayOrientation? = nil,
                screenFromSession: simd_double4x4 = matrix_identity_double4x4,
                transforms01FromFrame: [String: simd_double4x4] = [:],
                uiViewportNativeM: SIMD4<Double>? = nil) throws {
        let orientation = orientation ?? model.defaultOrientation
        let displayFromPortrait = simd_inverse(orientation.portraitFromDisplay)
        let ui = try Self.uiCanvas(model: model, viewport: uiViewportNativeM, displayFromPortrait: displayFromPortrait)
        let rigidScreenFromSession = try Self.normalizedExternalPose(screenFromSession, name: "screenFromSession")
        var calibrated: [String: simd_double4x4] = [:]
        for (name, transform) in transforms01FromFrame {
            let definition = try Self.definition(name, in: model)
            guard definition.status == .defined, definition.geometryScope == "abstract_optical_convention" else {
                throw DeviceFrameError.invalidCalibrationFrame(definition.definitionName)
            }
            guard calibrated[definition.definitionName] == nil else {
                throw DeviceFrameError.duplicateCalibration(definition.definitionName)
            }
            calibrated[definition.definitionName] = try Self.normalizedExternalPose(transform, name: definition.definitionName)
        }
        self.model = model
        self.orientation = orientation
        self.screenFromSession = rigidScreenFromSession
        self.calibratedScreenTransforms = calibrated
        self.displayFromPortrait = displayFromPortrait
        self.uiOriginInScreenM = ui?.origin
        self.uiCanvasSizeM = ui?.size
    }

    /// Accepts a two-digit code or a full, case-sensitive model frame ID.
    public func resolveFrame(_ name: String) throws -> ResolvedDeviceFrame {
        let definition = try Self.definition(name, in: model)
        guard definition.status != .reserved && definition.status != .roleOnly else {
            throw DeviceFrameError.undefinedFrame(definition.definitionName)
        }
        return try ResolvedDeviceFrame(canonicalName: definition.definitionName, orientation: orientation,
                                       definitionRevision: model.definitionRevision,
                                       screenFromFrame: screenTransform(definition))
    }

    /// Returns `T_target_from_source` as a column-vector matrix with translation in metres.
    public func transform(target: String, source: String) throws -> simd_double4x4 {
        let screenFromTarget = try resolveFrame(target).screenFromFrame
        let screenFromSource = try resolveFrame(source).screenFromFrame
        return simd_inverse(screenFromTarget) * screenFromSource
    }

    /// Compose a model transform with a caller-supplied world pose of the current frame 01.
    public func worldFromFrame(_ source: String, worldFrom01: simd_double4x4) throws -> simd_double4x4 {
        let rigidWorldFrom01 = try Self.normalizedExternalPose(worldFrom01, name: "worldFrom01")
        let screenFromSource = try resolveFrame(source).screenFromFrame
        return rigidWorldFrom01 * screenFromSource
    }

    /// Accept a single-precision tracking pose directly after it has been aligned to frame 01.
    public func worldFromFrame(_ source: String, worldFrom01: simd_float4x4) throws -> simd_double4x4 {
        let columns = worldFrom01.columns
        let pose = simd_double4x4(columns: (SIMD4<Double>(columns.0), SIMD4<Double>(columns.1),
                                          SIMD4<Double>(columns.2), SIMD4<Double>(columns.3)))
        return try worldFromFrame(source, worldFrom01: pose)
    }

    private static func definition(_ name: String, in model: DeviceModel) throws -> DeviceModel.Definition {
        let canonical = name.replacingOccurrences(of: "′", with: "'")
            .replacingOccurrences(of: "″", with: "''").replacingOccurrences(of: "‴", with: "'''")
        let prefix = "\(model.modelKey)_"
        let code = canonical.hasPrefix(prefix) ? String(canonical.dropFirst(prefix.count)) : canonical
        guard let definition = model.definitions[code] else { throw DeviceFrameError.unknownFrame(name) }
        return definition
    }

    private func screenTransform(_ definition: DeviceModel.Definition) throws -> simd_double4x4 {
        if let calibrated = calibratedScreenTransforms[definition.definitionName] { return calibrated }
        if definition.geometryScope == "abstract_optical_convention" {
            throw DeviceFrameError.calibrationRequired(definition.definitionName)
        }
        switch definition.origin?.rule {
        case "user_or_session_defined": return screenFromSession
        case "body_bounding_rectangle_center_on_screen_surface": return matrix_identity_double4x4
        case "back_datum_center":
            return try transform(definition, origin: SIMD3(0, 0, -model.dimensions.screenToBackM))
        case "ui_canvas_pixel_grid_top_left_on_screen_plane":
            guard let origin = uiOriginInScreenM else { throw DeviceFrameError.undefinedFrame(definition.definitionName) }
            return try transform(definition, origin: origin)
        default:
            if let portrait = definition.origin?.positionInPortrait01M {
                let source = try Self.position(portrait, name: definition.definitionName)
                let current = (displayFromPortrait * SIMD4(source, 1)).xyz
                return try transform(definition, origin: current)
            }
            if let position = definition.origin?.positionIn01M {
                return try transform(definition, origin: Self.position(position, name: definition.definitionName))
            }
            if definition.origin?.sameAs == "\(model.modelKey)_01" {
                return try transform(definition, origin: .zero)
            }
            throw DeviceFrameError.invalidModelData("Missing origin for \(definition.definitionName).")
        }
    }

    private func transform(_ definition: DeviceModel.Definition, origin: SIMD3<Double>) throws -> simd_double4x4 {
        var matrix = matrix_identity_double4x4
        if let rows = definition.axes?.rotationIn01 {
            guard rows.count == 3, rows.allSatisfy({ $0.count == 3 }) else {
                throw DeviceFrameError.invalidModelData("Invalid rotation for \(definition.definitionName).")
            }
            for i in 0..<3 { matrix[i] = SIMD4(rows[0][i], rows[1][i], rows[2][i], 0) }
        } else if let axes = definition.axes,
                  axes.x == "display_right", axes.y == "display_down", axes.z == "screen_inward" {
            matrix.columns.1.y = -1
            matrix.columns.2.z = -1
        } else if definition.axes?.sameAs != "\(model.modelKey)_01" {
            throw DeviceFrameError.invalidModelData("Missing axes for \(definition.definitionName).")
        }
        matrix.columns.3 = SIMD4(origin, 1)
        try Self.validateRigid(matrix, name: definition.definitionName)
        return matrix
    }

    private static func position(_ values: [Double], name: String) throws -> SIMD3<Double> {
        guard values.count == 3, values.allSatisfy(\.isFinite) else {
            throw DeviceFrameError.invalidModelData("Invalid origin for \(name).")
        }
        return SIMD3(values[0], values[1], values[2])
    }

    private static func uiCanvas(model: DeviceModel, viewport: SIMD4<Double>?,
                                 displayFromPortrait: simd_double4x4) throws -> (origin: SIMD3<Double>, size: SIMD2<Double>)? {
        if model.definitions["04"]?.status == .roleOnly {
            if viewport != nil { throw DeviceFrameError.undefinedFrame(model.modelKey + "_04") }
            return nil
        }
        guard let active = model.definitions["04"]?.origin?.activeBoundsNativeM, active.count == 4,
              active.allSatisfy(\.isFinite), active[0] >= 0, active[1] >= 0,
              active[2] > active[0], active[3] > active[1],
              active[2] <= model.dimensions.widthM, active[3] <= model.dimensions.heightM else {
            throw DeviceFrameError.invalidModelData("Invalid active display bounds for \(model.modelKey).")
        }
        let bounds = viewport ?? SIMD4(active[0], active[1], active[2], active[3])
        let epsilon = 1e-12
        guard bounds.x >= 0, bounds.y >= 0, bounds.x >= active[0] - epsilon, bounds.y >= active[1] - epsilon,
              bounds.z <= active[2] + epsilon, bounds.w <= active[3] + epsilon,
              bounds.z > bounds.x, bounds.w > bounds.y else { throw DeviceFrameError.invalidViewport }
        let corners = [(bounds.x, bounds.y), (bounds.z, bounds.y), (bounds.z, bounds.w), (bounds.x, bounds.w)]
            .map { u, v in
                displayFromPortrait * SIMD4(u - model.dimensions.widthM / 2,
                                            model.dimensions.heightM / 2 - v, 0, 1)
            }
        let extents = corners.dropFirst().reduce((min: corners[0], max: corners[0])) { extents, corner in
            (simd_min(extents.min, corner), simd_max(extents.max, corner))
        }
        return (SIMD3(extents.min.x, extents.max.y, 0),
                SIMD2(extents.max.x - extents.min.x, extents.max.y - extents.min.y))
    }

    private static func validateRigid(_ matrix: simd_double4x4, name: String,
                                      rotationTolerance: Double = 1e-8) throws {
        for column in 0..<4 {
            for row in 0..<4 where !matrix[column][row].isFinite {
                throw DeviceFrameError.invalidRigidTransform(name)
            }
            guard abs(matrix[column].w - (column == 3 ? 1 : 0)) <= 1e-9 else {
                throw DeviceFrameError.invalidRigidTransform(name)
            }
        }
        let rotation = simd_double3x3(matrix.columns.0.xyz, matrix.columns.1.xyz, matrix.columns.2.xyz)
        guard abs(simd_determinant(rotation) - 1) <= rotationTolerance else {
            throw DeviceFrameError.invalidRigidTransform(name)
        }
        for i in 0..<3 {
            for j in 0..<3 where abs(simd_dot(rotation[i], rotation[j]) - (i == j ? 1 : 0)) > rotationTolerance {
                throw DeviceFrameError.invalidRigidTransform(name)
            }
        }
    }

    static func normalizedExternalPose(_ matrix: simd_double4x4, name: String) throws -> simd_double4x4 {
        // Reject scale, shear, reflections and invalid input before correcting tracking roundoff.
        try validateRigid(matrix, name: name, rotationTolerance: externalRotationTolerance)
        let basis = simd_double3x3(matrix.columns.0.xyz, matrix.columns.1.xyz, matrix.columns.2.xyz)
        let restored = simd_double3x3(simd_normalize(simd_quatd(basis)))
        return simd_double4x4(columns: (SIMD4(restored.columns.0, 0), SIMD4(restored.columns.1, 0),
                                       SIMD4(restored.columns.2, 0), SIMD4(matrix.columns.3.xyz, 1)))
    }
}

private extension SIMD4 where Scalar == Double {
    var xyz: SIMD3<Double> { SIMD3(x, y, z) }
}
