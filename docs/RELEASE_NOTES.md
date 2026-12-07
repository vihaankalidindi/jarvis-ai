# Jarvis 0.2.3 Alpha

**Alpha build. Live device checks remain.** This patch replaces the separate setup utility and browser handoff with a real **Jarvis.app** in Applications. The Mac app opens the full bundled dashboard in its own window, starts and stops its private local services, shows first-run progress and the authenticator key, and provides menu bar access to logs and the approved knowledge folder.

- The Apple silicon installer includes the compiled Mac app, built dashboard assets, approved blue AI orb, and precompiled Calendar and Reminders helper. Installed users do not need a source checkout, Node, or Xcode Command Line Tools.
- First launch downloads missing free local runtime, model, and voice files. It reuses existing Ollama models when possible. The dashboard remains voice first with a visible Text toggle. Choose **Start listening** in Chat while its window is open.
- Local plan actions can be read, created, edited, and marked open, done, or cut through Jarvis. Every change requires its own approval and is audited.
- Existing private data workspaces, Muse Bridge, model routing, approvals, and encrypted backup and restore remain in the source build. Muse source enrollment, tailnet configuration, and backup destinations still require owner setup.

**Start here:** [Mac setup](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.2.3/docs/FINAL_SETUP.md). The attached `Jarvis-0.2.3.pkg` is unsigned and runs on Apple silicon macOS 14 or later.

The automated suite uses synthetic speech and Ollama fixtures. A live Mac microphone, EventKit permission prompts, Tailscale iPhone access, paired Watch, and scheduled backup destinations must be checked on those devices. See the [device checklist](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.2.3/docs/device-checks.md).

No paid API is required. Local models are the default, and cloud fallback is off in the package.
