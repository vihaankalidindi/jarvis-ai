# Jarvis 0.2.2 Alpha

**Alpha build. Live device checks remain.** The Apple silicon package now includes the full private dashboard. Jarvis opens in voice mode with a visible Text toggle, an approved blue AI orb, and a redesigned dark interface.

This patch also fixes source file names that collided on case-insensitive macOS filesystems during the 0.2.1 package build.

- Local Kokoro British voice profile with a calmer pace, plus Piper voice choices. This is an original profile, not a movie actor clone.
- Local plan actions can be read, created, edited, and marked open, done, or cut through Jarvis. Every change requires its own approval and is audited.
- Setup installs the dashboard, local vector memory dependencies, a memory search model, and the Mac Calendar and Reminders helper when Apple Command Line Tools are available. The authenticator key is shown in the setup app; the private dashboard opens from its **Open Jarvis** button. A folder picker lets you approve one read-only knowledge folder.
- Existing private data workspaces, Muse Bridge, model routing, approvals, and encrypted backup and restore remain available. Muse source enrollment, tailnet configuration, and backup destinations still require owner setup.

**Start here:** [Mac setup](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.2.2/docs/FINAL_SETUP.md). The attached `Jarvis-Setup-0.2.2.pkg` is unsigned and runs on Apple silicon macOS 14 or later.

The automated suite uses synthetic speech and Ollama fixtures. A live Mac microphone, EventKit permission prompts, Tailscale iPhone access, paired Watch, and scheduled backup destinations must be checked on those devices. See the [device checklist](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.2.2/docs/device-checks.md).

No paid API is required. Local models are the default, and cloud fallback is off in the package.
