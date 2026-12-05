import SwiftUI
import Foundation
import UserNotifications
import WatchConnectivity

@MainActor
final class WatchAssistant: NSObject, ObservableObject, WCSessionDelegate {
    @Published var voice = true
    @Published var active = false
    @Published var transcript = ""
    @Published var answer = ""
    @Published var status = ""
    @Published var draft = ""
    @Published var approval: JarvisApproval?

    private let mic = JarvisMicrophone()
    private let speaker = JarvisSpeaker()
    private var recording: Task<Void, Never>?
    private var transmitting = false
    private var audioParts: [String: [Int: Data]] = [:]
    private var oneTap = false

    override init() {
        super.init()
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    private func send(_ packet: [String: Any]) {
        guard WCSession.default.isReachable else {
            status = "Connect to your iPhone."
            return
        }
        WCSession.default.sendMessage(packet, replyHandler: nil) { [weak self] _ in
            Task { @MainActor in self?.status = "The iPhone relay is unavailable." }
        }
    }

    func start(immediate: Bool = false) {
        guard WCSession.default.isReachable else { status = "Open Jarvis on your iPhone first."; return }
        stop()
        oneTap = immediate
        voice = true
        active = true
        status = "Connecting to iPhone"
        send(["kind": "open", "immediate": immediate])
    }

    func stop() {
        if active { send(["kind": "close"]) }
        recording?.cancel()
        recording = nil
        mic.stop()
        speaker.stop()
        active = false
        transmitting = false
    }

    private func beginCapture() {
        transmitting = true
        guard recording == nil else { return }
        do {
            let audio = try mic.start()
            recording = Task {
                var batch = Data()
                for await frame in audio {
                    if !transmitting || speaker.busy { batch.removeAll(); continue }
                    batch.append(frame)
                    if batch.count >= 10_240 {
                        send(["kind": "audio", "audio": batch])
                        batch.removeAll(keepingCapacity: true)
                    }
                }
            }
        } catch {
            stop()
            status = error.localizedDescription
        }
    }

    func ask() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        draft = ""
        answer = ""
        transcript = text
        send(["kind": "text", "prompt": text])
    }

    func decide(_ approved: Bool) {
        if let approval { send(["kind": "decision", "id": approval.id, "approved": approved]) }
        approval = nil
    }

    private func apply(_ event: JarvisEvent) {
        switch event.type {
        case "listening":
            if active { beginCapture(); status = "Listening for Jarvis" }
        case "wake":
            transcript = ""
            answer = ""
            beginCapture()
            status = "Speak now"
        case "partial", "transcript": transcript = event.text ?? ""
        case "speaking": transmitting = false; status = "Answering"
        case "delta": answer += event.text ?? ""
        case "approval":
            if let id = event.id, let summary = event.summary { approval = JarvisApproval(id: id, summary: summary) }
        case "done":
            if oneTap {
                send(["kind": "close"])
                recording?.cancel()
                recording = nil
                mic.stop()
                active = false
                transmitting = false
            }
            status = ""
        case "error":
            stop()
            status = event.message ?? "The iPhone relay failed."
        case "notice": status = event.message ?? ""
        default: break
        }
    }

    func alerts() async {
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
        await schedule(WCSession.default.receivedApplicationContext)
    }

    private func schedule(_ context: [String: Any]) async {
        guard let data = context["alarms"] as? Data,
              let alarms = try? JSONDecoder().decode([JarvisAlarm].self, from: data)
        else { return }
        let now = Date().timeIntervalSince1970
        let server = context["server"] as? String ?? "server"
        for alarm in alarms where alarm.due > now {
            let content = UNMutableNotificationContent()
            content.title = alarm.title
            content.sound = .default
            try? await UNUserNotificationCenter.current().add(UNNotificationRequest(
                identifier: "\(server).\(alarm.id)", content: content,
                trigger: UNTimeIntervalNotificationTrigger(timeInterval: max(1, alarm.due - now), repeats: false)
            ))
        }
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {}

    nonisolated func session(_ session: WCSession, didReceiveApplicationContext context: [String: Any]) {
        Task { @MainActor in await schedule(context) }
    }

    nonisolated func session(_ session: WCSession, didReceiveMessage packet: [String: Any]) {
        Task { @MainActor in
            if let data = packet["event"] as? Data, let event = try? JSONDecoder().decode(JarvisEvent.self, from: data) {
                apply(event)
            } else if let token = packet["token"] as? String, let part = packet["part"] as? Int,
                      let parts = packet["parts"] as? Int, let audio = packet["audio"] as? Data,
                      (1...350).contains(parts), (0..<parts).contains(part) {
                if audioParts.count >= 8 && audioParts[token] == nil { audioParts.removeAll() }
                audioParts[token, default: [:]][part] = audio
                if let received = audioParts[token], received.count == parts {
                    speaker.add((0..<parts).reduce(into: Data()) { result, index in result.append(received[index]!) })
                    audioParts[token] = nil
                }
            }
        }
    }
}

@main
struct JarvisWatch: App {
    @StateObject private var assistant = WatchAssistant()
    @Environment(\.scenePhase) private var scenePhase
    var body: some Scene {
        WindowGroup {
            ScrollView {
                VStack(alignment: .leading, spacing: 9) {
                    Toggle("Voice", isOn: $assistant.voice)
                    if assistant.voice {
                        Button(assistant.active ? "Stop listening" : "Start listening") {
                            if assistant.active { assistant.stop() } else { assistant.start() }
                        }
                    } else {
                        TextField("Ask Jarvis", text: $assistant.draft)
                        Button("Send") { assistant.ask() }
                    }
                    if !assistant.status.isEmpty { Text(assistant.status).font(.footnote) }
                    if !assistant.transcript.isEmpty { Text(assistant.transcript).foregroundStyle(.secondary) }
                    if !assistant.answer.isEmpty { Text(assistant.answer) }
                    if let approval = assistant.approval {
                        Text(approval.summary)
                        Button("Approve") { assistant.decide(true) }
                        Button("Decline") { assistant.decide(false) }
                    }
                    Button("Enable reminder alerts") { Task { await assistant.alerts() } }.font(.footnote)
                }
            }
            .navigationTitle("Jarvis")
            .onChange(of: assistant.voice) { _, voice in if !voice { assistant.stop() } }
            .onChange(of: scenePhase) { _, phase in if phase == .background { assistant.stop() } }
            .onOpenURL { url in if url.scheme == "jarvis", url.host == "ask" { assistant.start(immediate: true) } }
        }
    }
}
