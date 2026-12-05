import Foundation
import UserNotifications

final class ServerAlerts: NSObject, UNUserNotificationCenterDelegate {
    static let presentation = ServerAlerts()

    static func authorize() async -> Bool {
        let center = UNUserNotificationCenter.current()
        center.delegate = presentation
        return (try? await center.requestAuthorization(options: [.alert, .sound])) == true
    }

    @MainActor
    static func schedule(_ alarms: [JarvisAlarm], server: String) async {
        let center = UNUserNotificationCenter.current()
        center.delegate = presentation
        let now = Date().timeIntervalSince1970
        let saved = UserDefaults.standard.dictionary(forKey: "jarvis.scheduled.\(server)") as? [String: Double] ?? [:]
        var recent = saved.filter { $0.value > now - 86400 }
        for alarm in alarms where alarm.due > now - 120 {
            let key = "jarvis.\(server).\(alarm.id)"
            if recent[key] == alarm.due { continue }
            let content = UNMutableNotificationContent()
            content.title = alarm.title
            content.sound = .default
            let trigger = UNTimeIntervalNotificationTrigger(timeInterval: max(1, alarm.due - now), repeats: false)
            let request = UNNotificationRequest(identifier: key, content: content, trigger: trigger)
            do {
                try await center.add(request)
                recent[key] = alarm.due
            } catch { continue }
        }
        UserDefaults.standard.set(recent, forKey: "jarvis.scheduled.\(server)")
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter, willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
    ) {
        completionHandler([.banner, .sound])
    }
}
