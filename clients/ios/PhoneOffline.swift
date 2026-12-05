import Foundation
import FoundationModels

enum PhoneOffline {
    static func tryAnswer(_ prompt: String, after error: Error, partialAnswer: String) async -> String? {
        guard let network = error as? URLError, partialAnswer.isEmpty, prompt.count <= 280,
              [.notConnectedToInternet, .cannotFindHost, .cannotConnectToHost, .networkConnectionLost, .timedOut].contains(network.code),
              SystemLanguageModel.default.isAvailable
        else { return nil }
        let model = LanguageModelSession(instructions: "Answer small general questions in at most 50 words. You have no tools or personal context. Never claim to have taken an action.")
        guard let response = try? await model.respond(to: prompt) else { return nil }
        return String(response.content.prefix(600))
    }
}
