import Foundation
import SwiftUI

@MainActor
final class JarvisModel: ObservableObject {
    @Published var voiceMode = true
    @Published var listening = false
    @Published var thinking = false
    @Published var draft = ""
    @Published var answer = ""
    @Published var transcript = ""
    @Published var status = ""
    @Published var messages: [JarvisMessage] = []
    @Published var approvals: [JarvisApproval] = []

    private let microphone = JarvisMicrophone()
    private let speaker = JarvisSpeaker()
    private var socket: URLSessionWebSocketTask?
    private var sender: Task<Void, Never>?
    private var receiver: Task<Void, Never>?
    private var muted = true

    func refresh(_ api: JarvisAPI) async {
        do {
            messages = try await api.get("v1/history", as: [JarvisMessage].self)
        } catch {
            status = error.localizedDescription
        }
    }

    func ask(_ api: JarvisAPI, intent: String, allowCloud: Bool, photo: Data? = nil) async {
        let prompt = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty, !thinking else { return }
        thinking = true
        draft = ""
        transcript = prompt
        answer = ""
        status = ""
        defer { thinking = false }
        do {
            try await api.chat(prompt, intent: intent, allowCloud: allowCloud, photo: photo) { event in
                self.apply(event)
            }
            await refresh(api)
            transcript = ""
            answer = ""
        } catch {
            #if os(iOS)
            if photo == nil, let text = await PhoneOffline.tryAnswer(prompt, after: error, partialAnswer: answer) {
                answer = text
                status = "Answered on this iPhone"
                return
            }
            #endif
            status = error.localizedDescription
        }
    }

    func decide(_ api: JarvisAPI, approval: JarvisApproval, approved: Bool) async {
        do {
            status = try await api.decide(approval, approved: approved)
        } catch {
            status = error.localizedDescription
        }
        approvals.removeAll { $0.id == approval.id }
    }

    func apply(_ event: JarvisEvent) {
        switch event.type {
        case "listening":
            muted = false
            status = "Listening for Jarvis"
        case "wake":
            transcript = ""
            answer = ""
            status = "Speak now"
        case "partial", "transcript":
            transcript = event.text ?? ""
        case "speaking":
            muted = true
            status = "Answering"
        case "delta":
            answer += event.text ?? ""
        case "audio":
            if let wav = event.wav.flatMap({ Data(base64Encoded: $0) }) { speaker.add(wav) }
        case "notice", "error":
            status = event.message ?? ""
        case "approval":
            if let id = event.id, let summary = event.summary {
                approvals.append(JarvisApproval(id: id, summary: summary))
            }
        default:
            break
        }
    }

    func start(_ api: JarvisAPI, intent: String, voiceName: String) {
        guard !listening else { return }
        do {
            let audio = try microphone.start()
            let connection = try api.voice(intent: intent, voiceName: voiceName)
            socket = connection
            muted = true
            listening = true
            status = "Connecting microphone"
            sender = Task {
                do {
                    for await frame in audio where !muted && !speaker.busy {
                        try await connection.send(.data(frame))
                    }
                } catch {
                    if !Task.isCancelled && socket === connection { failed(error) }
                }
            }
            receiver = Task {
                do {
                    while !Task.isCancelled {
                        let packet = try await connection.receive()
                        if case let .string(line) = packet {
                            let event = try JSONDecoder().decode(JarvisEvent.self, from: Data(line.utf8))
                            apply(event)
                            if event.type == "done" {
                                await refresh(api)
                                transcript = ""
                                answer = ""
                            }
                        }
                    }
                } catch {
                    if !Task.isCancelled && socket === connection { failed(error) }
                }
            }
        } catch {
            failed(error)
        }
    }

    private func failed(_ error: Error) {
        stop()
        status = error.localizedDescription
    }

    func stop() {
        sender?.cancel()
        receiver?.cancel()
        socket?.cancel(with: .normalClosure, reason: nil)
        socket = nil
        microphone.stop()
        speaker.stop()
        listening = false
        muted = true
        status = ""
    }
}
