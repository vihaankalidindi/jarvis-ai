import EventKit
import Foundation

struct BridgeError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
    init(_ message: String) { self.message = message }
}

@main
struct AutomationBridge {
    static func field(_ name: String, _ input: [String: Any]) throws -> String {
        guard let value = input[name] as? String, !value.isEmpty else {
            throw BridgeError("Missing \(name).")
        }
        return value
    }

    static func date(_ name: String, _ input: [String: Any]) throws -> Date {
        let value = try field(name, input)
        let formatter = ISO8601DateFormatter()
        if let parsed = formatter.date(from: value) { return parsed }
        formatter.formatOptions.insert(.withFractionalSeconds)
        guard let parsed = formatter.date(from: value) else {
            throw BridgeError("Use an ISO 8601 time for \(name).")
        }
        return parsed
    }

    static func main() async {
        do {
            guard CommandLine.arguments.count == 2,
                  let input = try JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile()) as? [String: Any]
            else { throw BridgeError("Supply one operation and its JSON arguments.") }
            let operation = CommandLine.arguments[1]
            let store = EKEventStore()
            switch operation {
            case "calendar-list", "calendar-create", "calendar-update":
                guard try await store.requestFullAccessToEvents() else {
                    throw BridgeError("Allow calendar access in System Settings.")
                }
                let start = try date("start", input)
                let end = try date("end", input)
                guard start < end else { throw BridgeError("The event end must follow its start.") }
                if operation == "calendar-list" {
                    let range = store.predicateForEvents(withStart: start, end: end, calendars: nil)
                    let events = store.events(matching: range).sorted { $0.startDate < $1.startDate }
                    let formatter = DateFormatter()
                    formatter.dateStyle = .medium
                    formatter.timeStyle = .short
                    let lines = events.prefix(50).map { event in
                        "\(formatter.string(from: event.startDate)) — \(event.title ?? "Event") [\(event.eventIdentifier ?? "")]"
                    }
                    print(lines.isEmpty ? "Your calendar is clear in that range." : lines.joined(separator: "\n"))
                    return
                }
                let event: EKEvent
                if operation == "calendar-update" {
                    let id = try field("event_id", input)
                    guard let existing = store.event(withIdentifier: id) else { throw BridgeError("The event was not found.") }
                    event = existing
                } else {
                    guard let calendar = store.defaultCalendarForNewEvents else {
                        throw BridgeError("Set a default calendar in Calendar settings.")
                    }
                    event = EKEvent(eventStore: store)
                    event.calendar = calendar
                }
                event.title = try field("title", input)
                event.startDate = start
                event.endDate = end
                try store.save(event, span: .thisEvent)
                print("Saved \(event.title ?? "the event") in Calendar.")
            case "reminder-create":
                guard try await store.requestFullAccessToReminders() else {
                    throw BridgeError("Allow Reminders access in System Settings.")
                }
                guard let calendar = store.defaultCalendarForNewReminders() else {
                    throw BridgeError("Set a default list in Reminders settings.")
                }
                let reminder = EKReminder(eventStore: store)
                let due = try date("due", input)
                reminder.calendar = calendar
                reminder.title = try field("title", input)
                var dueComponents = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: due)
                dueComponents.timeZone = .current
                reminder.dueDateComponents = dueComponents
                reminder.addAlarm(EKAlarm(absoluteDate: due))
                try store.save(reminder, commit: true)
                print("Saved \(reminder.title ?? "the reminder") in Reminders.")
            default:
                throw BridgeError("Unknown automation operation.")
            }
        } catch {
            FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
            exit(1)
        }
    }
}
