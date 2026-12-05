import SwiftUI

@main
@MainActor
struct JarvisPhone: App {
    @StateObject private var model = JarvisModel()
    @AppStorage("jarvis.server") private var address = jarvisDefaultAddress
    @AppStorage("jarvis.notifications") private var notifications = false
    @Environment(\.scenePhase) private var scenePhase

    init() {
        WatchRelay.shared.activate()
    }

    var body: some Scene {
        WindowGroup {
            VStack(spacing: 0) {
                JarvisView(model: model)
                if !notifications {
                    Button("Enable reminder alerts") {
                        Task {
                            notifications = await ServerAlerts.authorize()
                            if notifications { await PhoneAlarms.fetch(address) }
                        }
                    }
                    .padding(.bottom)
                }
            }
            .task(id: address) {
                WatchRelay.shared.pausePhoneListening = { model.stop() }
                while !Task.isCancelled {
                    if scenePhase == .active { await PhoneAlarms.fetch(address) }
                    try? await Task.sleep(for: .seconds(15))
                }
            }
            .onChange(of: scenePhase) { _, phase in
                if phase == .background {
                    model.stop()
                    if notifications { PhoneAlarms.nextRefresh() }
                }
            }
        }
        .backgroundTask(.appRefresh(PhoneAlarms.refreshID)) {
            PhoneAlarms.nextRefresh()
            await PhoneAlarms.fetch(UserDefaults.standard.string(forKey: "jarvis.server") ?? "")
        }
    }
}
