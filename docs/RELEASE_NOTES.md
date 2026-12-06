# Jarvis 0.2.0 Alpha

**Alpha build. Device and service checks remain.** This release completes the reviewed chief-of-staff source roadmap. The full build runs on your own Mac with local Ollama, SQLite, Whisper, and Piper. The signed-in web dashboard now opens in voice mode and offers a visible Text toggle.

- Goals, daily briefing, career and skills, private Money dashboard, Income Lab, cited Intelligence, and Organizer workspaces.
- Scoped Muse Bridge with encrypted records, freshness labels, wants, a mock client, and exact approval before computer-control tasks.
- Browser voice over a signed-in socket. The server transcribes and speaks locally, and outside actions still require an individual approval.
- A five-step Setup view, a local M4 Pro model benchmark, and encrypted backup and restore of database, private configuration, and server keys.

**Start here:** [full Mac source setup](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.2.0/docs/FINAL_SETUP.md). The attached `Jarvis-Setup-0.2.0.pkg` is an unsigned **basic voice/text installer** for Apple silicon. It does not configure the full chief-of-staff dashboard; follow the source setup for that.

The automated suite uses synthetic Muse, speech, and Ollama fixtures. A live Mac microphone, EventKit permissions, Tailscale iPhone access, paired Watch, and scheduled backup destinations must be checked on those devices. See the [device checklist](https://github.com/vihaankalidindi/jarvis-ai/blob/v0.2.0/docs/device-checks.md).

No paid APIs are required. Local models are the default. Any optional cloud fallback remains off in the example configuration and subject to the existing free-tier and per-request controls.
