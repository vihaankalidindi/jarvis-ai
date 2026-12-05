import BackgroundTasks
import Foundation

enum PhoneAlarms {
    static let refreshID = "local.jarvis.iphone.alarms"

    static func nextRefresh() {
        let request = BGAppRefreshTaskRequest(identifier: refreshID)
        request.earliestBeginDate = Date().addingTimeInterval(15 * 60)
        try? BGTaskScheduler.shared.submit(request)
    }

    static func fetch(_ address: String) async {
        guard UserDefaults.standard.bool(forKey: "jarvis.notifications"),
              let api = try? JarvisAPI(address),
              let alarms = try? await api.get("v1/alarms", as: [JarvisAlarm].self)
        else { return }
        await WatchRelay.shared.alarms(alarms, server: address)
        await ServerAlerts.schedule(alarms, server: address)
    }
}
