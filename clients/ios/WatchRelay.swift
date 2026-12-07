import Foundation
import WatchConnectivity

@MainActor
final class WatchRelay: NSObject, WCSessionDelegate {
    static let shared = WatchRelay()
    var pausePhoneListening: (() -> Void)?
    private var socket: URLSessionWebSocketTask?
    private var receiveTask: Task<Void, Never>?
    private var lastAlarmPacket: Data?

    func activate() {
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    func alarms(_ alarms: [JarvisAlarm], server: String) {
        guard WCSession.isSupported(), WCSession.default.activationState == .activated,
              WCSession.default.isPaired, WCSession.default.isWatchAppInstalled,
              let encoded = try? JSONEncoder().encode(alarms), encoded != lastAlarmPacket
        else { return }
        do {
            try WCSession.default.updateApplicationContext(["alarms": encoded, "server": server])
            lastAlarmPacket = encoded
        } catch { return }
    }

    private func send(_ event: JarvisEvent) {
        guard WCSession.default.isReachable else { return }
        if let wav = event.wav.flatMap({ Data(base64Encoded: $0) }) {
            let token = UUID().uuidString
            let parts = (wav.count + 23_999) / 24_000
            for part in 0..<parts {
                let start = part * 24_000
                WCSession.default.sendMessage([
                    "audio": wav.subdata(in: start..<min(start + 24_000, wav.count)),
                    "token": token, "part": part, "parts": parts,
                ], replyHandler: nil, errorHandler: nil)
            }
        } else if let encoded = try? JSONEncoder().encode(event) {
            WCSession.default.sendMessage(["event": encoded], replyHandler: nil, errorHandler: nil)
        }
    }

    private func close() {
        receiveTask?.cancel()
        socket?.cancel(with: .normalClosure, reason: nil)
        socket = nil
    }

    private func handle(_ packet: [String: Any]) async {
        guard let kind = packet["kind"] as? String else { return }
        if kind == "close" { close(); return }
        if kind == "audio" {
            if let data = packet["audio"] as? Data, data.count <= 32_000, data.count.isMultiple(of: 2) {
                try? await socket?.send(.data(data))
            }
            return
        }
        do {
            let defaults = UserDefaults.standard
            let api = try JarvisAPI(defaults.string(forKey: "jarvis.server") ?? "")
            let intent = defaults.string(forKey: "jarvis.intent") ?? "auto"
            switch kind {
            case "open":
                close()
                pausePhoneListening?()
                let connection = try api.voice(intent: intent, voiceName: defaults.string(forKey: "jarvis.voice") ?? "jarvis")
                socket = connection
                let immediate = packet["immediate"] as? Bool == true
                receiveTask = Task {
                    var waitingToArm = immediate
                    do {
                        while !Task.isCancelled {
                            let message = try await connection.receive()
                            if case let .string(line) = message {
                                let event = try JSONDecoder().decode(JarvisEvent.self, from: Data(line.utf8))
                                if waitingToArm && event.type == "listening" {
                                    waitingToArm = false
                                    try await connection.send(.string("start"))
                                } else { send(event) }
                            }
                        }
                    } catch {
                        if !Task.isCancelled { send(JarvisEvent(type: "error", message: error.localizedDescription)) }
                    }
                }
            case "finish": try await socket?.send(.string("stop"))
            case "text":
                guard let prompt = packet["prompt"] as? String else { return }
                try await api.chat(prompt, intent: intent, allowCloud: false) { self.send($0) }
            case "decision":
                if let id = packet["id"] as? String, let approved = packet["approved"] as? Bool {
                    let result = try await api.decide(JarvisApproval(id: id, summary: ""), approved: approved)
                    send(JarvisEvent(type: "notice", message: result))
                }
            default: break
            }
        } catch {
            send(JarvisEvent(type: "error", message: error.localizedDescription))
        }
    }

    nonisolated func session(_ session: WCSession, didReceiveMessage message: [String: Any]) {
        Task { @MainActor in await handle(message) }
    }

    nonisolated func sessionReachabilityDidChange(_ session: WCSession) {
        if !session.isReachable { Task { @MainActor in close() } }
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith activationState: WCSessionActivationState, error: Error?) {}
    nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}
    nonisolated func sessionDidDeactivate(_ session: WCSession) { session.activate() }
}
