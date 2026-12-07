import AppKit
import WebKit

@main
struct JarvisMain {
    static func main() {
        let application = NSApplication.shared
        let delegate = JarvisApplication()
        application.delegate = delegate
        application.run()
    }
}

/// The installed product owns its local server and presents the bundled dashboard in a Mac window.
final class JarvisApplication: NSObject, NSApplicationDelegate, NSWindowDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private let fileManager = FileManager.default
    private var window: NSWindow!
    private var webView: WKWebView!
    private var welcome: NSView!
    private var statusLabel: NSTextField!
    private var keyLabel: NSTextField!
    private var actionButton: NSButton!
    private var menuItem: NSStatusItem?
    private var worker: Process?
    private var workerLog: FileHandle?
    private var poller: Timer?
    private var serverPort: Int?
    private var showingWorkspace = false
    private var restartOnExit = false
    private var lastStatus = ""
    private var session: URL!
    private var support: URL!

    func applicationDidFinishLaunching(_ notification: Notification) {
        support = fileManager.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Jarvis", isDirectory: true)
        do {
            try fileManager.createDirectory(at: support, withIntermediateDirectories: true,
                                            attributes: [.posixPermissions: 0o700])
        } catch {
            showError("Jarvis could not create its local data folder: \(error.localizedDescription)")
            return
        }
        createWindow()
        createMenuBarItem()
        NSApp.activate(ignoringOtherApps: true)
        startWorker()
    }

    func applicationWillTerminate(_ notification: Notification) {
        poller?.invalidate()
        if let worker, worker.isRunning {
            worker.terminate()
            worker.waitUntilExit()
        }
        try? workerLog?.close()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWindow()
        return true
    }

    private func createWindow() {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1180, height: 780),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable],
                              backing: .buffered, defer: false)
        window.title = "Jarvis"
        window.minSize = NSSize(width: 880, height: 620)
        window.center()
        window.delegate = self

        let container = NSView(frame: window.contentView!.bounds)
        container.wantsLayer = true
        container.layer?.backgroundColor = NSColor(srgbRed: 0.035, green: 0.075, blue: 0.12, alpha: 1).cgColor
        window.contentView = container

        let configuration = WKWebViewConfiguration()
        configuration.userContentController.add(self, name: "jarvis")
        let webView = WKWebView(frame: container.bounds, configuration: configuration)
        webView.translatesAutoresizingMaskIntoConstraints = false
        webView.isHidden = true
        webView.uiDelegate = self
        webView.navigationDelegate = self
        container.addSubview(webView)
        NSLayoutConstraint.activate([
            webView.leadingAnchor.constraint(equalTo: container.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: container.trailingAnchor),
            webView.topAnchor.constraint(equalTo: container.topAnchor),
            webView.bottomAnchor.constraint(equalTo: container.bottomAnchor)
        ])

        let welcome = NSView(frame: container.bounds)
        welcome.translatesAutoresizingMaskIntoConstraints = false
        container.addSubview(welcome)
        NSLayoutConstraint.activate([
            welcome.leadingAnchor.constraint(equalTo: container.leadingAnchor),
            welcome.trailingAnchor.constraint(equalTo: container.trailingAnchor),
            welcome.topAnchor.constraint(equalTo: container.topAnchor),
            welcome.bottomAnchor.constraint(equalTo: container.bottomAnchor)
        ])

        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 19
        stack.translatesAutoresizingMaskIntoConstraints = false
        welcome.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: welcome.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: welcome.centerYAnchor),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 610),
            stack.leadingAnchor.constraint(greaterThanOrEqualTo: welcome.leadingAnchor, constant: 32),
            stack.trailingAnchor.constraint(lessThanOrEqualTo: welcome.trailingAnchor, constant: -32)
        ])

        if let icon = Bundle.main.url(forResource: "Jarvis", withExtension: "png"),
           let image = NSImage(contentsOf: icon) {
            NSApp.applicationIconImage = image
            let view = NSImageView(image: image)
            view.imageScaling = .scaleProportionallyUpOrDown
            view.widthAnchor.constraint(equalToConstant: 100).isActive = true
            view.heightAnchor.constraint(equalToConstant: 100).isActive = true
            stack.addArrangedSubview(view)
        }

        let title = label("JARVIS", size: 32, weight: .semibold, color: .white)
        stack.addArrangedSubview(title)
        let subtitle = label("Your private assistant, ready on this Mac.", size: 16,
                             weight: .regular, color: NSColor(white: 0.77, alpha: 1))
        stack.addArrangedSubview(subtitle)
        let status = label("Preparing Jarvis…", size: 14, weight: .medium,
                           color: NSColor(srgbRed: 0.46, green: 0.82, blue: 0.98, alpha: 1))
        status.alignment = .center
        status.maximumNumberOfLines = 3
        stack.addArrangedSubview(status)
        let key = label("", size: 13, weight: .regular, color: .white)
        key.alignment = .center
        key.maximumNumberOfLines = 4
        key.isSelectable = true
        key.isHidden = true
        stack.addArrangedSubview(key)

        let action = NSButton(title: "Open Jarvis", target: self, action: #selector(openWorkspace))
        action.bezelStyle = .rounded
        action.controlSize = .large
        action.isEnabled = false
        stack.addArrangedSubview(action)
        let hint = label("First launch installs free local models and speech files. Downloads may take a while.",
                         size: 12, weight: .regular, color: NSColor(white: 0.58, alpha: 1))
        hint.alignment = .center
        hint.maximumNumberOfLines = 2
        stack.addArrangedSubview(hint)

        self.window = window
        self.webView = webView
        self.welcome = welcome
        self.statusLabel = status
        self.keyLabel = key
        self.actionButton = action
        window.makeKeyAndOrderFront(nil)
    }

    private func label(_ value: String, size: CGFloat, weight: NSFont.Weight, color: NSColor) -> NSTextField {
        let field = NSTextField(labelWithString: value)
        field.font = .systemFont(ofSize: size, weight: weight)
        field.textColor = color
        field.lineBreakMode = .byWordWrapping
        return field
    }

    private func createMenuBarItem() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.image = NSImage(systemSymbolName: "sparkles", accessibilityDescription: "Jarvis")
        item.button?.title = "Jarvis"
        let menu = NSMenu()
        menu.addItem(NSMenuItem(title: "Show Jarvis", action: #selector(showWindow), keyEquivalent: "j"))
        menu.addItem(NSMenuItem(title: "Choose Knowledge Folder…", action: #selector(chooseKnowledgeFolder), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Show Login Key…", action: #selector(showLoginKey), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Open Logs…", action: #selector(openLogs), keyEquivalent: ""))
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Quit Jarvis", action: #selector(quit), keyEquivalent: "q"))
        for entry in menu.items { entry.target = self }
        item.menu = menu
        menuItem = item
    }

    @objc private func showWindow() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func quit() { NSApp.terminate(nil) }

    private func startWorker() {
        guard worker?.isRunning != true else { return }
        session = support.appendingPathComponent("sessions/\(UUID().uuidString)", isDirectory: true)
        do {
            try fileManager.createDirectory(at: session, withIntermediateDirectories: true,
                                            attributes: [.posixPermissions: 0o700])
        } catch {
            statusLabel.stringValue = "Could not create a local session: \(error.localizedDescription)"
            return
        }
        serverPort = nil
        showingWorkspace = false
        webView.isHidden = true
        welcome.isHidden = false
        actionButton.isEnabled = false
        actionButton.title = "Open Jarvis"
        keyLabel.isHidden = true
        lastStatus = ""
        statusLabel.stringValue = "Preparing private local services…"
        let script = Bundle.main.resourceURL!.appendingPathComponent("bootstrap.sh")
        let process = Process()
        process.executableURL = script
        process.arguments = [support.path, session.path, "start"]
        let logURL = session.appendingPathComponent("setup.log")
        fileManager.createFile(atPath: logURL.path, contents: nil,
                               attributes: [.posixPermissions: 0o600])
        workerLog = FileHandle(forWritingAtPath: logURL.path)
        process.standardOutput = workerLog
        process.standardError = workerLog
        process.terminationHandler = { [weak self] task in
            DispatchQueue.main.async { self?.workerEnded(task.terminationStatus) }
        }
        do {
            try process.run()
            worker = process
            poller?.invalidate()
            poller = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
                self?.refreshStatus()
            }
        } catch {
            statusLabel.stringValue = "Could not start Jarvis: \(error.localizedDescription)"
            actionButton.title = "Retry"
            actionButton.isEnabled = true
        }
    }

    private func refreshStatus() {
        let statusURL = session.appendingPathComponent("status")
        if let text = try? String(contentsOf: statusURL, encoding: .utf8), text != lastStatus {
            lastStatus = text
            statusLabel.stringValue = text.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        guard serverPort == nil,
              let text = try? String(contentsOf: session.appendingPathComponent("ready"), encoding: .utf8),
              let port = Int(text.trimmingCharacters(in: .whitespacesAndNewlines)) else { return }
        serverPort = port
        actionButton.isEnabled = true
        if UserDefaults.standard.bool(forKey: "jarvis.onboarded") {
            openWorkspace()
        } else if let key = loginKey() {
            keyLabel.stringValue = "Add this key to Apple Passwords or an authenticator, then enter its code in Jarvis:\n\(key)"
            keyLabel.isHidden = false
        }
    }

    private func workerEnded(_ status: Int32) {
        poller?.invalidate()
        worker = nil
        if showingWorkspace {
            showingWorkspace = false
            webView.isHidden = true
            welcome.isHidden = false
        }
        serverPort = nil
        let message = (try? String(contentsOf: session.appendingPathComponent("status"), encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        statusLabel.stringValue = message?.isEmpty == false ? message! : "Jarvis stopped (\(status))."
        actionButton.title = "Restart Jarvis"
        actionButton.isEnabled = true
        if restartOnExit {
            restartOnExit = false
            startWorker()
        }
    }

    @objc private func openWorkspace() {
        guard let port = serverPort else {
            startWorker()
            return
        }
        guard let url = URL(string: "http://127.0.0.1:\(port)/") else { return }
        UserDefaults.standard.set(true, forKey: "jarvis.onboarded")
        showingWorkspace = true
        webView.load(URLRequest(url: url))
        webView.isHidden = false
        welcome.isHidden = true
        showWindow()
    }

    private func loginKey() -> String? {
        (try? String(contentsOf: session.appendingPathComponent("authenticator-key"), encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    @objc private func showLoginKey() {
        guard let key = loginKey() else {
            showError("The login key is available after Jarvis finishes starting.")
            return
        }
        let alert = NSAlert()
        alert.messageText = "Jarvis login key"
        alert.informativeText = "Add this key to Apple Passwords or another authenticator:\n\n\(key)\n\nKeep this key private."
        alert.addButton(withTitle: "Copy Key")
        alert.addButton(withTitle: "Close")
        if alert.runModal() == .alertFirstButtonReturn {
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(key, forType: .string)
        }
    }

    @objc private func chooseKnowledgeFolder() {
        let picker = NSOpenPanel()
        picker.message = "Approve one folder Jarvis may read for answers. Changes take effect after restart."
        picker.canChooseDirectories = true
        picker.canChooseFiles = false
        picker.allowsMultipleSelection = false
        guard picker.runModal() == .OK, let url = picker.url else { return }
        do {
            let path = url.resolvingSymlinksInPath().path
            try (path + "\n").write(
                to: support.appendingPathComponent("knowledge-folder"), atomically: true, encoding: .utf8)
            picked("knowledge-folder", path: path)
            showError("Knowledge folder saved. Quit and reopen Jarvis to use it.")
        } catch {
            showError("Could not save the folder: \(error.localizedDescription)")
        }
    }

    @objc private func openLogs() { NSWorkspace.shared.open(session) }

    private func trusted(_ frame: WKFrameInfo) -> Bool {
        frame.securityOrigin.host == "127.0.0.1" && frame.securityOrigin.port == serverPort
    }

    private func picked(_ purpose: String, path: String) {
        guard let data = try? JSONSerialization.data(withJSONObject: ["purpose": purpose, "path": path]),
              let json = String(data: data, encoding: .utf8) else { return }
        webView.evaluateJavaScript("window.dispatchEvent(new CustomEvent('jarvis-picked', {detail: \(json)}))")
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard trusted(message.frameInfo), let body = message.body as? [String: String],
              let action = body["action"] else { return }
        switch action {
        case "restart":
            if let worker, worker.isRunning {
                restartOnExit = true
                worker.terminate()
            }
        case "knowledge-folder":
            chooseKnowledgeFolder()
        case "remove-knowledge-folder":
            let alert = NSAlert()
            alert.messageText = "Remove Jarvis file access?"
            alert.informativeText = "Jarvis will stop reading this approved folder after restart."
            alert.addButton(withTitle: "Remove Access")
            alert.addButton(withTitle: "Cancel")
            if alert.runModal() == .alertFirstButtonReturn {
                try? fileManager.removeItem(at: support.appendingPathComponent("knowledge-folder"))
                picked("knowledge-folder", path: "")
            }
        case "app-bundle":
            let picker = NSOpenPanel()
            picker.canChooseDirectories = false
            picker.canChooseFiles = true
            picker.allowsMultipleSelection = false
            if picker.runModal() == .OK, let url = picker.url,
               url.pathExtension == "app", let identifier = Bundle(url: url)?.bundleIdentifier {
                picked("app-bundle", path: identifier)
            }
        case "backup-folder", "restore-file":
            let picker = NSOpenPanel()
            picker.canChooseDirectories = action == "backup-folder"
            picker.canChooseFiles = action == "restore-file"
            picker.allowsMultipleSelection = false
            if picker.runModal() == .OK, let path = picker.url?.path { picked(action, path: path) }
        case "open-inbox":
            let inbox = support.appendingPathComponent("inbox", isDirectory: true)
            try? fileManager.createDirectory(at: inbox, withIntermediateDirectories: true,
                                             attributes: [.posixPermissions: 0o700])
            NSWorkspace.shared.open(inbox)
        case "open-tailscale":
            let installed = URL(fileURLWithPath: "/Applications/Tailscale.app")
            if fileManager.fileExists(atPath: installed.path) {
                NSWorkspace.shared.open(installed)
            } else if let url = URL(string: "https://tailscale.com/download/mac") {
                NSWorkspace.shared.open(url)
            }
        default:
            break
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        guard trusted(frame) else { completionHandler(false); return }
        let alert = NSAlert()
        alert.messageText = "Confirm in Jarvis"
        alert.informativeText = message
        alert.addButton(withTitle: "Confirm")
        alert.addButton(withTitle: "Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        guard trusted(frame) else { completionHandler(nil); return }
        let alert = NSAlert()
        alert.messageText = "Confirm in Jarvis"
        alert.informativeText = prompt
        let input = NSTextField(string: defaultText ?? "")
        input.frame = NSRect(x: 0, y: 0, width: 330, height: 24)
        alert.accessoryView = input
        alert.addButton(withTitle: "Continue")
        alert.addButton(withTitle: "Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn ? input.stringValue : nil)
    }

    private func showError(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Jarvis"
        alert.informativeText = message
        alert.runModal()
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(origin.host == "127.0.0.1" && origin.port == serverPort
                        ? .grant : .deny)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.cancel)
            return
        }
        if url.scheme == "http" && url.host == "127.0.0.1" && url.port == serverPort {
            decisionHandler(.allow)
        } else {
            if navigationAction.navigationType == .linkActivated { NSWorkspace.shared.open(url) }
            decisionHandler(.cancel)
        }
    }
}
