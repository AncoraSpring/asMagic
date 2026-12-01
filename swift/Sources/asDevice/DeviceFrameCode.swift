import Foundation
import simd

/// Standard members. The selected model revision determines which are registered.
public enum DeviceFrameCode: String, Codable, CaseIterable, Sendable {
    case session = "00"
    case reference = "01"
    case screenInward = "02"
    case rearBody = "03"
    case uiOrigin = "04"
    case mainCamera = "11"
    case ultrawideCamera = "12"
    case lidar = "13"
    case frontCamera = "14"
    case flash = "15"
    case telephotoCamera = "16"

    public func canonicalName(modelKey: String) -> String { "\(modelKey)_\(rawValue)" }
}

public extension DeviceFrames {
    func resolveFrame(_ code: DeviceFrameCode) throws -> ResolvedDeviceFrame {
        try resolveFrame(code.rawValue)
    }

    /// A value suitable for composition, JSON and point conversion.
    func rigidTransform(target: DeviceFrameCode, source: DeviceFrameCode) throws -> RigidTransform {
        try RigidTransform(transform(target: target.rawValue, source: source.rawValue))
    }

    func transformPoint(_ pointM: SIMD3<Double>, target: DeviceFrameCode,
                        source: DeviceFrameCode) throws -> SIMD3<Double> {
        try rigidTransform(target: target, source: source).applyPoint(pointM)
    }

    func transformDirection(_ direction: SIMD3<Double>, target: DeviceFrameCode,
                            source: DeviceFrameCode) throws -> SIMD3<Double> {
        try rigidTransform(target: target, source: source).applyDirection(direction)
    }

    /// Continuous UI grid: (0,0) is the canvas boundary; pixel (i,j)'s centre is (i+.5,j+.5).
    /// Canvas size is in pixels, +u right and +v down. Result is a metric point on the UI plane.
    func pixelToFrame(_ pixel: SIMD2<Double>, canvasSizePx: SIMD2<Int>,
                      target: DeviceFrameCode = .reference) throws -> SIMD3<Double> {
        guard canvasSizePx.x > 0, canvasSizePx.y > 0, pixel.x.isFinite, pixel.y.isFinite else {
            throw DeviceFrameError.invalidViewport
        }
        guard let uiCanvasSizeM else { throw DeviceFrameError.undefinedFrame(model.modelKey + "_04") }
        let point = SIMD3(pixel.x * uiCanvasSizeM.x / Double(canvasSizePx.x),
                          -pixel.y * uiCanvasSizeM.y / Double(canvasSizePx.y), 0)
        return try transformPoint(point, target: target, source: .uiOrigin)
    }

    /// Inverse UI-plane map. Rejects off-plane points; preserves out-of-bounds pixels.
    func frameToPixel(_ pointM: SIMD3<Double>, canvasSizePx: SIMD2<Int>,
                      source: DeviceFrameCode = .reference) throws -> SIMD2<Double> {
        guard canvasSizePx.x > 0, canvasSizePx.y > 0,
              pointM.x.isFinite, pointM.y.isFinite, pointM.z.isFinite else {
            throw DeviceFrameError.invalidViewport
        }
        let point = try transformPoint(pointM, target: .uiOrigin, source: source)
        guard abs(point.z) <= 1e-9 else { throw DeviceFrameError.pointOutsideUIPlane }
        guard let uiCanvasSizeM else { throw DeviceFrameError.undefinedFrame(model.modelKey + "_04") }
        return SIMD2(point.x * Double(canvasSizePx.x) / uiCanvasSizeM.x,
                     -point.y * Double(canvasSizePx.y) / uiCanvasSizeM.y)
    }
}
