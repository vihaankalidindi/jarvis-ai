import SwiftUI

@main
struct JarvisMac: App {
    @StateObject private var model = JarvisModel()
    @AppStorage("jarvis.server") private var address = jarvisDefaultAddress
    @AppStorage("jarvis.notifications") private var notifications = false
    @State private var alarmMonitor: Task<Void, Never>?
    @Environment(\.openWindow) private var openWindow

    var body: some Scene {
        WindowGroup("Jarvis", id: "jarvis") {
            JarvisView(model: model).frame(minWidth: 420, minHeight: 460)
                .onAppear(perform: monitorAlarms)
        }
        MenuBarExtra("Jarvis", systemImage: "waveform") {
            Button("Open Jarvis") { openWindow(id: "jarvis") }
            if model.listening { Button("Stop listening") { model.stop() } }
            if !notifications {
                Button("Enable reminder alerts") {
                    Task { notifications = await ServerAlerts.authorize(); monitorAlarms() }
                }
            }
        }
        Settings { JarvisSettings().frame(width: 460) }
    }

    private func monitorAlarms() {
        guard alarmMonitor == nil else { return }
        alarmMonitor = Task {
            while !Task.isCancelled {
                if notifications, let api = try? JarvisAPI(address),
                   let alarms = try? await api.get("v1/alarms", as: [JarvisAlarm].self) {
                    await ServerAlerts.schedule(alarms, server: address)
                }
                try? await Task.sleep(for: .seconds(10))
            }
        }
    }
}
