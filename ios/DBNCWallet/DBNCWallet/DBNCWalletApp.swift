import SwiftUI
import UIKit

@main
struct DBNCWalletApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var model = WalletModel()
    @Environment(\.scenePhase) private var phase

    init() {
        // Unit tests start a node of their own on a test network.
        if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] == nil {
            Node.shared.start()
        }
    }

    var body: some Scene {
        WindowGroup {
            RootView().environmentObject(model)
        }
        .onChange(of: phase) { p in
            switch p {
            case .background: model.backgrounded(); appDelegate.keepAliveBriefly()
            case .active: model.foregrounded()
            default: break
            }
        }
    }
}

final class AppDelegate: NSObject, UIApplicationDelegate {
    private var task: UIBackgroundTaskIdentifier = .invalid

    /// Gives the node a little time to finish what it's writing after the app leaves the screen.
    func keepAliveBriefly() {
        guard task == .invalid else { return }
        task = UIApplication.shared.beginBackgroundTask(withName: "dbnc-node") { [weak self] in self?.endTask() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 25) { [weak self] in self?.endTask() }
    }

    private func endTask() {
        guard task != .invalid else { return }
        UIApplication.shared.endBackgroundTask(task)
        task = .invalid
    }

    func applicationWillTerminate(_ application: UIApplication) {
        // Let the node save and close its files.
        let done = DispatchSemaphore(value: 0)
        Task.detached {
            await Node.shared.stop()
            done.signal()
        }
        _ = done.wait(timeout: .now() + 4)
    }
}
