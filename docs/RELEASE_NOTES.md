# Jarvis 0.3.0 Alpha

**Alpha build. Live device checks remain.** This release brings connection and automation setup into **Jarvis.app**. The installed Mac app now starts Muse Bridge and its local inbox automatically. The Sources screen creates scoped connections, shows exactly what each source may send or read, copies Muse instructions, and lets you pause, resume, rotate, revoke, or forget a connection.

- **Control Center:** Choose local fast, planning, coding, and vision models; download free Ollama models; allow Messages, apps, and Shortcuts; and turn individual assistant tools on or off. Every action that sends, changes, or controls something still requires its own confirmation.
- **Private data:** Choose or remove the knowledge folder, open the local inbox, and manage Muse scopes and approved tasks in the app. Muse tokens remain in Mac Keychain; the app copies the credential and integration instructions to the clipboard only after you approve that step.
- **Remote access:** Enter a Tailscale host, login, and admitted device IPs in Control Center. Jarvis attempts to configure Tailscale Serve on restart. The Tailscale app must be installed and signed in separately; the Control Center reports when that route could not start.
- **Encrypted backups:** The package includes free age tools. Choose destinations, schedule a nightly encrypted copy, run a backup, restore into a new folder, and switch to a verified restore from the app. Jarvis keeps the previous data folder.
- The installer still includes the compiled Apple silicon Mac app, dashboard assets, Calendar and Reminders helper, and local voice. First launch downloads missing free runtime, model, and speech files.

**Start here:** [Mac setup](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.3.0/docs/FINAL_SETUP.md). The attached `Jarvis-0.3.0.pkg` is unsigned and runs on Apple silicon macOS 14 or later.

The automated suite uses fixtures. A live Mac microphone, EventKit permissions, Tailscale iPhone access, paired Watch, and scheduled backup destinations still require checks on those devices. See the [device checklist](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.3.0/docs/device-checks.md).

No paid API is required. Cloud fallback remains off in the package.
