import Foundation

struct JarvisEvent: Codable {
    let type: String
    var text: String?
    var message: String?
    var id: String?
    var summary: String?
    var wav: String?
}

struct JarvisApproval: Identifiable {
    let id: String
    let summary: String
}

struct JarvisAlarm: Codable, Identifiable {
    let id: Int
    let due: Double
    let title: String
    let kind: String
}

struct JarvisFailure: LocalizedError {
    let detail: String
    var errorDescription: String? { detail }
    init(_ detail: String) { self.detail = detail }
}
