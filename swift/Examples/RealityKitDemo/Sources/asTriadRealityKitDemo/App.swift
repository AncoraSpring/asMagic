import RealityKit
import SwiftUI
import asTriad

@main
struct TriadDemoApp: App {
    var body: some SwiftUI.Scene {
        WindowGroup("asTriad · RealityKit") {
            TriadDemoView()
                .frame(minWidth: 680, minHeight: 540)
        }
    }
}

@MainActor
private final class PreviewScene: ObservableObject {
    let view = ARView(frame: .zero)
    var frame: asTriad?
    @Published var error: String?

    init() {
        view.environment.background = .color(.init(red: 0.06, green: 0.085, blue: 0.12, alpha: 1))
        do {
            let frame = try asTriad(size: 20)
            self.frame = frame
            let anchor = AnchorEntity(world: .zero)
            anchor.addChild(frame.entity)

            let camera = PerspectiveCamera()
            camera.camera.fieldOfViewInDegrees = 40
            camera.camera.near = 0.001
            camera.look(at: [0.02, 0.02, 0.02], from: [0.20, 0.16, 0.24], relativeTo: nil)
            anchor.addChild(camera)

            let key = DirectionalLight()
            key.light.intensity = 2500
            key.look(at: .zero, from: [0.2, 0.4, 0.3], relativeTo: nil)
            anchor.addChild(key)
            let fill = DirectionalLight()
            fill.light.intensity = 1200
            fill.look(at: .zero, from: [-0.3, 0.1, -0.2], relativeTo: nil)
            anchor.addChild(fill)
            view.scene.addAnchor(anchor)
        } catch {
            self.error = error.localizedDescription
        }
    }

    func update(size: Double, x: Bool, y: Bool, z: Bool, labels: Bool) {
        do {
            try frame?.setSize(Float(size))
            var axes: TriadAxes = []
            if x { axes.insert(.x) }
            if y { axes.insert(.y) }
            if z { axes.insert(.z) }
            frame?.axes = axes
            frame?.showsLabels = labels
        } catch {
            self.error = error.localizedDescription
        }
    }
}

private struct RealityCanvas: NSViewRepresentable {
    let view: ARView
    func makeNSView(context: Context) -> ARView { view }
    func updateNSView(_ nsView: ARView, context: Context) {}
}

@MainActor
private struct TriadDemoView: View {
    @StateObject private var scene = PreviewScene()
    @State private var diameter = 20.0
    @State private var x = true
    @State private var y = true
    @State private var z = true
    @State private var labels = true

    var body: some View {
        VStack(spacing: 0) {
            RealityCanvas(view: scene.view)
                .accessibilityLabel("asTriad RealityKit preview")
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text("Sphere diameter")
                    Spacer()
                    Text("\(Int(diameter)) mm").monospacedDigit()
                }
                Slider(value: $diameter, in: 8...40, step: 1)
                    .accessibilityLabel("Sphere diameter in millimeters")
                HStack(spacing: 24) {
                    Toggle("X", isOn: $x)
                    Toggle("Y", isOn: $y)
                    Toggle("Z", isOn: $z)
                    Spacer()
                    Toggle("Labels", isOn: $labels)
                }
                if let error = scene.error {
                    Text(error).foregroundStyle(.red)
                }
            }
            .padding(24)
        }
        .onChange(of: diameter) { _ in update() }
        .onChange(of: x) { _ in update() }
        .onChange(of: y) { _ in update() }
        .onChange(of: z) { _ in update() }
        .onChange(of: labels) { _ in update() }
    }

    private func update() {
        scene.update(size: diameter, x: x, y: y, z: z, labels: labels)
    }
}
