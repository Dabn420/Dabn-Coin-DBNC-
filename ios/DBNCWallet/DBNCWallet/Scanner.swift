import AVFoundation
import SwiftUI
import UIKit

/// Scans a QR code with the camera and hands back its text.
struct ScannerView: View {
    var found: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var problem: String?

    var body: some View {
        ZStack(alignment: .bottom) {
            CameraPreview(found: { text in
                found(text)
                dismiss()
            }, failed: { problem = $0 })
            .ignoresSafeArea()
            VStack(spacing: 12) {
                Text(problem ?? "Point the camera at a DBNC QR code.")
                    .font(Theme.serif(16))
                    .foregroundColor(problem == nil ? Theme.bright : Theme.bad)
                    .multilineTextAlignment(.center)
                GoldButton("Cancel", filled: false) { dismiss() }
            }
            .padding(20)
            .background(Theme.bg.opacity(0.85))
        }
        .background(Color.black)
    }
}

private struct CameraPreview: UIViewControllerRepresentable {
    var found: (String) -> Void
    var failed: (String) -> Void

    func makeUIViewController(context: Context) -> ScannerController {
        let c = ScannerController()
        c.found = found
        c.failed = failed
        return c
    }

    func updateUIViewController(_ uiViewController: ScannerController, context: Context) {}
}

final class ScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    var found: ((String) -> Void)?
    var failed: ((String) -> Void)?
    private let session = AVCaptureSession()
    private var preview: AVCaptureVideoPreviewLayer?
    private var done = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            setUp()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { ok in
                DispatchQueue.main.async { ok ? self.setUp() : self.failed?("Camera access is off. Turn it on in Settings → DBNC Wallet.") }
            }
        default:
            failed?("Camera access is off. Turn it on in Settings → DBNC Wallet.")
        }
    }

    private func setUp() {
        guard let device = AVCaptureDevice.default(for: .video),
              let input = try? AVCaptureDeviceInput(device: device),
              session.canAddInput(input) else {
            failed?("This iPhone's camera isn't available.")
            return
        }
        session.addInput(input)
        let output = AVCaptureMetadataOutput()
        guard session.canAddOutput(output) else { return }
        session.addOutput(output)
        output.setMetadataObjectsDelegate(self, queue: .main)
        output.metadataObjectTypes = [.qr]
        let layer = AVCaptureVideoPreviewLayer(session: session)
        layer.videoGravity = .resizeAspectFill
        layer.frame = view.layer.bounds
        view.layer.addSublayer(layer)
        preview = layer
        DispatchQueue.global(qos: .userInitiated).async { self.session.startRunning() }
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        preview?.frame = view.layer.bounds
    }

    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        if session.isRunning { session.stopRunning() }
    }

    func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput metadataObjects: [AVMetadataObject], from connection: AVCaptureConnection) {
        guard !done, let code = metadataObjects.first as? AVMetadataMachineReadableCodeObject, let text = code.stringValue else { return }
        done = true
        UINotificationFeedbackGenerator().notificationOccurred(.success)
        session.stopRunning()
        found?(text)
    }
}
