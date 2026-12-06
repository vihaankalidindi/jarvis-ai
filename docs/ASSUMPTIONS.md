# Assumptions

## Scope and host

- The phase roadmap in `PROMPT.md` applies to the chief-of-staff expansion. The existing alpha server, CLI, native clients, installer, and version keep their own milestone history.
- The M4 Pro Mac is the first host for the expansion. Ollama defaults to the same machine. The endpoint can point at another device on the tailnet when the user has one available. The server still binds to loopback for a local HTTPS proxy.
- `qwen3:8b` is the fast default because it fits both host machines. `gpt-oss:20b` is the planning default for the M4 Pro Mac with 24 GB of unified memory. A desktop uses the configured fast model for planning unless a different local planning model is set.
- The React, TypeScript, Vite, and Tailwind PWA lives under `web/`. It uses the existing agent and approvals. The Chat panel now starts in voice mode and streams microphone frames to the signed-in server for local transcription and speech. The Capture panel and iPhone Shortcut remain available. Browsers require an explicit click and microphone permission before wake listening begins.
- The Income Lab treats its cash reserve as an owner estimate and uses a 30-day net burn rate for runway. Intelligence uses the available Muse snapshots and owner notes. Its weekly counts describe imported signals, and a local model interpretation is optional. [Lab guide](LAB.md)

## Configuration

The top-level keys are in [the example TOML file](../config/jarvis.example.toml). With `JARVIS_CONFIG` set, the example opts into local-only model routing. Existing launches without a TOML file retain the alpha fallback path if already configured. That path still requires the existing free-tier checks and per-request approval.

| TOML key | Environment override | Default |
| --- | --- | --- |
| `port` | `JARVIS_PORT` | `8765` |
| `data_dir` | `JARVIS_DATA_DIR` | `data`, relative to the server's working directory |
| `ollama_url` | `JARVIS_OLLAMA_URL` or `JARVIS_OLLAMA_PORT` | `http://127.0.0.1:11434` |
| `fast_model` | `JARVIS_FAST_MODEL` | `qwen3:8b` |
| `planning_model` | `JARVIS_PLANNING_MODEL` | `gpt-oss:20b` |
| `allow_free_cloud` | `JARVIS_ALLOW_FREE_CLOUD` (`0` or `1`) | `false` |
| `briefing.timezone` | Set in TOML | `UTC` |
| `briefing.daily_time` | Set in TOML | Disabled |
| `briefing.weekly_time` | Set in TOML | Disabled |
| `briefing.topics` | Set in TOML | Cybersecurity, risk, regulation, and job market |

`JARVIS_OLLAMA_URL` wins when both endpoint variables are set. Export `JARVIS_PORT` in the alpha CLI's terminal if the server uses a custom port. The CLI reads its connection settings from its environment.

Keep credentials in the server's private runtime environment for existing alpha features. The chief-of-staff integrations will store secrets in macOS Keychain. User records live in SQLite. `JARVIS_MEMORY=1` enables sqlite-vec search with the locally installed `nomic-embed-text` model.

`JARVIS_DASHBOARD=1` enables the dashboard after building the frontend and enrolling its authenticator. The macOS authenticator secret is in Keychain. `JARVIS_NTFY_URL` is optional and accepts a loopback or numeric Tailscale address for a self-hosted ntfy topic. [Dashboard setup](DASHBOARD.md)
