import Foundation

/// Read-only nominal model data. Loading it does not provide a physical phone's tracked pose.
public struct DeviceModel: Sendable {
    public struct Availability: Equatable, Sendable {
        public let modelKey: String
        public let displayName: String
        public let chip: String?
        public let latestRevision: Int
        public let revisions: [Int]
    }

    /// Bundled model/revision catalog for discovery capability negotiation.
    private static let registry: Catalog = {
        guard let url = Bundle.module.url(forResource: "catalog", withExtension: "json", subdirectory: "Models"),
              let data = try? Data(contentsOf: url),
              let catalog = try? JSONDecoder().decode(Catalog.self, from: data) else {
            preconditionFailure("Missing or invalid bundled asDevice catalog")
        }
        return catalog
    }()

    private static let catalog = registry.models.merging(registry.legacyModels) { current, _ in current }

    public static let availableModels: [Availability] = registry.models.keys.sorted().map { key in
        let entry = catalog[key]!
        return Availability(modelKey: key, displayName: entry.displayName, chip: entry.chip,
                            latestRevision: entry.latestRevision, revisions: entry.swiftRevisions)
    }

    private struct Catalog: Decodable, Sendable {
        let models: [String: CatalogEntry]
        let legacyModels: [String: CatalogEntry]
        enum CodingKeys: String, CodingKey { case models, legacyModels = "legacy_models" }
    }
    private struct CatalogEntry: Decodable, Sendable {
        let displayName: String
        let chip: String?
        let latestRevision: Int
        let swiftRevisions: [Int]
        let revisions: [String: String]
        enum CodingKeys: String, CodingKey {
            case displayName = "display_name", chip
            case latestRevision = "latest_revision", swiftRevisions = "swift_revisions", revisions
        }
    }

    public static func supports(modelKey: String, revision: Int) -> Bool {
        catalog[modelKey]?.swiftRevisions.contains(revision) == true
    }

    public struct Dimensions: Decodable, Sendable {
        public let widthM: Double
        public let heightM: Double
        public let screenToBackM: Double
        public let bodyThicknessM: Double
        public let displayActiveWidthM: Double?
        public let displayActiveHeightM: Double?

        enum CodingKeys: String, CodingKey {
            case widthM = "width_m", heightM = "height_m", screenToBackM = "screen_to_back_m"
            case bodyThicknessM = "body_thickness_m", displayActiveWidthM = "display_active_width_m"
            case displayActiveHeightM = "display_active_height_m"
        }
    }

    public let modelKey: String
    public let displayName: String
    public let chip: String?
    public let appleModelName: String?
    public let definitionRevision: Int
    public let defaultOrientation: DisplayOrientation
    public let dimensions: Dimensions
    let definitions: [String: Definition]

    /// Canonical IDs registered by this exact model definition revision.
    public var definitionNames: [String] { definitions.values.map(\.definitionName).sorted() }

    /// Registered roles with their geometry status and nominal portrait offsets.
    public struct FrameInfo: Sendable {
        public let name: String
        public let status: String
        public let sensorRole: String?
        public let originInPortrait01M: SIMD3<Double>?
        public let originInPortrait01XYM: SIMD2<Double>?
        public var isDefined: Bool { status == "defined" || status == "contextual" }
    }

    public var definedFrameNames: [String] {
        definitions.values.filter { $0.status == .defined || $0.status == .contextual }
            .map(\.definitionName).sorted()
    }

    /// Query a short code or full model frame identifier before resolving its transform.
    public func frameInfo(_ name: String) throws -> FrameInfo {
        let prefix = modelKey + "_"
        let code = name.hasPrefix(prefix) ? String(name.dropFirst(prefix.count)) : name
        guard let frame = definitions[code] else { throw DeviceFrameError.unknownFrame(name) }
        let resolved = try? DeviceFrames(model: self, orientation: .portrait).resolveFrame(code)
        let point = resolved?.originIn01M
        let xy = frame.origin?.positionInPortrait01XYM
        return FrameInfo(name: frame.definitionName, status: frame.status.rawValue, sensorRole: frame.sensorRole,
            originInPortrait01M: point,
            originInPortrait01XYM: xy.flatMap { $0.count == 2 ? SIMD2($0[0], $0[1]) : nil })
    }

    /// Load an exact model key; omitted revision selects that model's latest bundled definition.
    public static func load(modelKey: String = "iPhone17Pro", revision requestedRevision: Int? = nil) throws -> DeviceModel {
        let revision = requestedRevision ?? catalog[modelKey]?.latestRevision ?? 0
        guard supports(modelKey: modelKey, revision: revision) else {
            throw DeviceFrameError.unknownModel(modelKey, revision: revision)
        }
        let filename = String((catalog[modelKey]?.revisions[String(revision)] ?? "").dropLast(5))
        guard let url = Bundle.module.url(forResource: filename, withExtension: "json", subdirectory: "Models") else {
            throw DeviceFrameError.invalidModelData("Missing \(filename).json")
        }
        let resource = try JSONDecoder().decode(Resource.self, from: Data(contentsOf: url))
        guard resource.modelKey == modelKey, resource.definitionRevision == revision,
              resource.schemaVersion == "0.1", resource.unit == "m",
              [resource.dimensions.widthM, resource.dimensions.heightM, resource.dimensions.screenToBackM]
                  .allSatisfy({ $0.isFinite && $0 > 0 }),
              resource.definitions.allSatisfy({ $0.value.definitionName == "\(modelKey)_\($0.key)" }) else {
            throw DeviceFrameError.invalidModelData("Invalid \(filename).json identity, units or dimensions")
        }
        return DeviceModel(modelKey: modelKey, displayName: resource.displayName,
                           chip: resource.chip, appleModelName: resource.appleModelName,
                           definitionRevision: revision, defaultOrientation: resource.defaultOrientation,
                           dimensions: resource.dimensions, definitions: resource.definitions)
    }

    private struct Resource: Decodable {
        let schemaVersion: String
        let unit: String
        let modelKey: String
        let displayName: String
        let chip: String?
        let appleModelName: String?
        let definitionRevision: Int
        let defaultOrientation: DisplayOrientation
        let dimensions: Dimensions
        let definitions: [String: Definition]

        enum CodingKeys: String, CodingKey {
            case schemaVersion = "schema_version", unit, modelKey = "model_key", displayName = "display_name"
            case definitionRevision = "definition_revision", defaultOrientation = "default_orientation"
            case dimensions, definitions = "frame_definitions", chip, appleModelName = "apple_model_name"
        }
    }

    struct Definition: Decodable, Sendable {
        enum Status: String, Decodable, Sendable {
            case defined, contextual, provisional, reserved, roleOnly = "role_only"
        }

        struct Origin: Decodable, Sendable {
            let rule: String?
            let sameAs: String?
            let positionIn01M: [Double]?
            let positionInPortrait01M: [Double]?
            let activeBoundsNativeM: [Double]?
            let positionInPortrait01XYM: [Double]?

            enum CodingKeys: String, CodingKey {
                case rule, sameAs = "same_as"
                case positionIn01M = "position_in_01_m", positionInPortrait01M = "position_in_portrait_01_m"
                case activeBoundsNativeM = "active_bounds_native_m"
                case positionInPortrait01XYM = "position_in_portrait_01_xy_m"
            }
        }

        struct Axes: Decodable, Sendable {
            let sameAs: String?
            let x: String?
            let y: String?
            let z: String?
            let rotationIn01: [[Double]]?

            enum CodingKeys: String, CodingKey {
                case sameAs = "same_as", x, y, z, rotationIn01 = "rotation_in_01"
            }
        }

        let definitionName: String
        let status: Status
        let origin: Origin?
        let axes: Axes?
        let geometryScope: String?
        let sensorRole: String?

        enum CodingKeys: String, CodingKey {
            case definitionName = "definition_name", status, origin, axes, geometryScope = "geometry_scope"
            case sensorRole = "sensor_role"
        }
    }
}
