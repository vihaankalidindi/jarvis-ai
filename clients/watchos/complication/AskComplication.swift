import SwiftUI
import WidgetKit

struct AskEntry: TimelineEntry { let date: Date }

struct AskProvider: TimelineProvider {
    func placeholder(in context: Context) -> AskEntry { AskEntry(date: Date()) }
    func getSnapshot(in context: Context, completion: @escaping (AskEntry) -> Void) {
        completion(placeholder(in: context))
    }
    func getTimeline(in context: Context, completion: @escaping (Timeline<AskEntry>) -> Void) {
        completion(Timeline(entries: [placeholder(in: context)], policy: .never))
    }
}

@main
struct AskComplication: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "JarvisAsk", provider: AskProvider()) { _ in
            Image(systemName: "waveform")
                .accessibilityLabel("Ask Jarvis")
                .widgetURL(URL(string: "jarvis://ask"))
                .containerBackground(for: .widget) { Color.clear }
        }
        .configurationDisplayName("Ask Jarvis")
        .description("Open the microphone for a question.")
        .supportedFamilies([.accessoryCircular, .accessoryRectangular])
    }
}
