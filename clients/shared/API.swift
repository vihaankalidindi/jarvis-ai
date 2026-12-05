import Foundation

#if os(iOS)
let jarvisDefaultAddress = ""
#else
let jarvisDefaultAddress = "http://127.0.0.1:8765"
#endif

struct JarvisMessage: Codable, Identifiable {
    let id: Int
    let role: String
    let content: String
}

final class LocalSessionDelegate: NSObject, URLSessionTaskDelegate {
    func urlSession(
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}

struct JarvisAPI {
    let base: URL
    private static let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.httpShouldSetCookies = false
        configuration.timeoutIntervalForRequest = 320
        return URLSession(configuration: configuration, delegate: LocalSessionDelegate(), delegateQueue: nil)
    }()

    init(_ address: String) throws {
        guard let url = URL(string: address.trimmingCharacters(in: .whitespacesAndNewlines)),
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              url.path.isEmpty || url.path == "/", let host = url.host?.lowercased(),
              Self.valid(host: host, scheme: url.scheme)
        else { throw JarvisFailure("Enter a localhost or HTTPS Tailscale server address.") }
        self.base = url
    }

    static func valid(host: String, scheme: String?) -> Bool {
        if scheme == "https", host.hasSuffix(".ts.net") { return true }
        #if os(macOS)
        return (host == "127.0.0.1" || host == "localhost") && scheme == "http"
        #else
        return false
        #endif
    }

    private func request(_ path: String, body: [String: Any]? = nil) throws -> URLRequest {
        var request = URLRequest(url: base.appending(path: path))
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        return request
    }

    private func requireSuccess(_ response: URLResponse) throws {
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
            throw JarvisFailure("The Jarvis server rejected the request.")
        }
    }

    func chat(
        _ text: String, intent: String, allowCloud: Bool, photo: Data? = nil,
        onEvent: (JarvisEvent) async throws -> Void
    ) async throws {
        var payload: [String: Any] = ["prompt": text, "intent": intent, "allow_free_cloud": allowCloud]
        if let photo { payload["image"] = photo.base64EncodedString() }
        let request = try request("v1/chat", body: payload)
        let (bytes, response) = try await Self.session.bytes(for: request)
        try requireSuccess(response)
        for try await line in bytes.lines where !line.isEmpty {
            let event = try JSONDecoder().decode(JarvisEvent.self, from: Data(line.utf8))
            try await onEvent(event)
            if event.type == "done" { return }
            if event.type == "error" { throw JarvisFailure(event.message ?? "Jarvis could not answer.") }
        }
        throw JarvisFailure("The answer stream ended early.")
    }

    func get<Value: Decodable>(_ path: String, as type: Value.Type) async throws -> Value {
        let (data, response) = try await Self.session.data(for: request(path))
        try requireSuccess(response)
        return try JSONDecoder().decode(type, from: data)
    }

    func decide(_ approval: JarvisApproval, approved: Bool) async throws -> String {
        guard approval.id.count == 32, approval.id.allSatisfy({ $0.isHexDigit }) else {
            throw JarvisFailure("Invalid approval ID.")
        }
        let (data, response) = try await Self.session.data(for: request(
            "v1/approvals/\(approval.id)", body: ["approved": approved]
        ))
        let result = try JSONDecoder().decode([String: String].self, from: data)
        if let detail = result["detail"] { throw JarvisFailure(detail) }
        try requireSuccess(response)
        return result["result"] ?? "Approval recorded."
    }

    func voice(intent: String, voiceName: String) throws -> URLSessionWebSocketTask {
        guard var url = URLComponents(url: base.appending(path: "v1/voice"), resolvingAgainstBaseURL: false) else {
            throw JarvisFailure("Invalid voice server address.")
        }
        url.scheme = base.scheme == "https" ? "wss" : "ws"
        url.queryItems = [URLQueryItem(name: "intent", value: intent), URLQueryItem(name: "voice_name", value: voiceName)]
        guard let address = url.url else { throw JarvisFailure("Invalid voice server address.") }
        let socket = Self.session.webSocketTask(with: address)
        socket.maximumMessageSize = 8_000_000
        socket.resume()
        return socket
    }
}
