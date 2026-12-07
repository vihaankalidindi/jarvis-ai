import SwiftUI
import UniformTypeIdentifiers

struct JarvisSettings: View {
    @AppStorage("jarvis.server") private var address = jarvisDefaultAddress
    @AppStorage("jarvis.intent") private var intent = "auto"
    @AppStorage("jarvis.voice") private var voice = "jarvis"

    var body: some View {
        Form {
            TextField("Server address", text: $address)
            Picker("Model", selection: $intent) {
                Text("Automatic").tag("auto")
                Text("Fast").tag("fast")
                Text("Reasoning").tag("reasoning")
                Text("Coding").tag("code")
                Text("Vision").tag("vision")
            }
            Picker("Voice", selection: $voice) {
                Text("Jarvis · British").tag("jarvis")
                Text("Lessac").tag("lessac")
                Text("Amy").tag("amy")
            }
        }
        .padding()
    }
}

struct JarvisView: View {
    @ObservedObject var model: JarvisModel
    @AppStorage("jarvis.server") private var address = jarvisDefaultAddress
    @AppStorage("jarvis.intent") private var intent = "auto"
    @AppStorage("jarvis.voice") private var voice = "jarvis"
    @State private var allowCloud = false
    @State private var settings = false
    @State private var approvalAlert: JarvisApproval?
    @State private var importing = false
    @State private var attachment: Data?
    @State private var attachmentName = ""

    private func usingServer(_ action: (JarvisAPI) -> Void) {
        do { action(try JarvisAPI(address)) }
        catch { model.status = error.localizedDescription }
    }

    var body: some View {
        VStack(spacing: 12) {
            HStack {
                Picker("Mode", selection: $model.voiceMode) {
                    Label("Voice", systemImage: "waveform").tag(true)
                    Label("Text", systemImage: "keyboard").tag(false)
                }
                .pickerStyle(.segmented)
                Button { settings = true } label: { Image(systemName: "gearshape") }
                    .accessibilityLabel("Settings")
            }
            ScrollViewReader { reader in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 14) {
                        ForEach(model.messages) { message in
                            bubble(message.role == "user" ? "You" : "Jarvis", message.content)
                        }
                        if !model.transcript.isEmpty { bubble("You", model.transcript) }
                        if !model.answer.isEmpty { bubble("Jarvis", model.answer) }
                        ForEach(model.approvals) { approval in
                            VStack(alignment: .leading, spacing: 6) {
                                Text(approval.summary)
                                HStack {
                                    Button("Approve") { decide(approval, true) }.buttonStyle(.borderedProminent)
                                    Button("Decline") { decide(approval, false) }
                                }
                            }
                        }
                        Color.clear.frame(height: 1).id("latest")
                    }
                }
                .onChange(of: model.messages.count) { _, _ in reader.scrollTo("latest", anchor: .bottom) }
                .onChange(of: model.answer) { _, _ in reader.scrollTo("latest", anchor: .bottom) }
            }
            if !model.status.isEmpty { Text(model.status).font(.footnote).foregroundStyle(.secondary) }
            if model.voiceMode {
                Button(model.listening ? "Stop listening" : "Start listening") {
                    if model.listening { model.stop() }
                    else { usingServer { model.start($0, intent: intent, voiceName: voice) } }
                }
                .buttonStyle(.borderedProminent)
            } else {
                Toggle("Allow free cloud fallback for this request", isOn: $allowCloud)
                    .font(.footnote)
                    .disabled(attachment != nil)
                HStack {
                    Button("Attach JPEG or PNG") { importing = true }
                    if attachment != nil {
                        Text(attachmentName).lineLimit(1)
                        Button("Remove") { attachment = nil }
                    }
                }
                HStack {
                    TextField("Ask Jarvis", text: $model.draft)
                        .textFieldStyle(.roundedBorder)
                        .onSubmit(submit)
                    Button("Send", action: submit)
                        .buttonStyle(.borderedProminent)
                        .disabled(model.thinking || model.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }
        .padding()
        .sheet(isPresented: $settings) {
            VStack {
                JarvisSettings()
                Button("Done") { settings = false }.padding()
            }
        }
        .task(id: address) {
            do { await model.refresh(try JarvisAPI(address)) }
            catch { model.status = error.localizedDescription }
        }
        .onChange(of: address) { _, _ in model.stop(); model.approvals = [] }
        .onChange(of: model.voiceMode) { _, enabled in if !enabled { model.stop() } }
        .onChange(of: voice) { _, _ in model.stop() }
        .onChange(of: intent) { _, _ in model.stop() }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.jpeg, .png]) { result in
            do {
                let file = try result.get()
                let scoped = file.startAccessingSecurityScopedResource()
                defer { if scoped { file.stopAccessingSecurityScopedResource() } }
                let input = try FileHandle(forReadingFrom: file)
                defer { try? input.close() }
                guard let data = try input.read(upToCount: 4_200_001), (1...4_200_000).contains(data.count) else {
                    throw JarvisFailure("Choose a JPEG or PNG no larger than 4.2 MB.")
                }
                attachment = data
                attachmentName = file.lastPathComponent
                allowCloud = false
            } catch { model.status = error.localizedDescription }
        }
        .onChange(of: model.approvals.first?.id) { _, _ in
            approvalAlert = model.approvals.first
        }
        .alert(item: $approvalAlert) { approval in
            Alert(title: Text("Confirm action"), message: Text(approval.summary),
                  primaryButton: .default(Text("Approve")) { decide(approval, true) },
                  secondaryButton: .cancel(Text("Decline")) { decide(approval, false) })
        }
    }

    private func bubble(_ role: String, _ text: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(role).font(.caption).foregroundStyle(.secondary)
            Text(text).textSelection(.enabled)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func submit() {
        usingServer { api in
            let confirmed = allowCloud
            let photo = attachment
            allowCloud = false
            attachment = nil
            Task { await model.ask(api, intent: intent, allowCloud: confirmed, photo: photo) }
        }
    }

    private func decide(_ approval: JarvisApproval, _ approved: Bool) {
        usingServer { api in Task { await model.decide(api, approval: approval, approved: approved) } }
    }
}
