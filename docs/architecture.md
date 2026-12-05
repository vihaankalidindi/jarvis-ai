# Jarvis architecture

```mermaid
flowchart LR
    Watch[Apple Watch] -->|WatchConnectivity| Phone[iPhone]
    Phone -->|Tailscale HTTPS| Server[Jarvis FastAPI server]
    Mac[Mac app] -->|Loopback or Tailscale| Server
    Terminal[Terminal] -->|Loopback| Server
    Server -->|Loopback| Ollama[Ollama models]
    Server --> Speech[Local Whisper and Piper]
    Server --> DB[SQLite with sqlite-vec]
    Server --> Tools[Local tools and Apple integrations]
    DB --> Age[Encrypted backup copies]
```

Use one active server so the Mac, iPhone, and Watch share conversation history, scheduled reminders, and memory. Run it on Windows for the always-on desktop profile or on the Mac for the larger models and Apple-native integrations. The restore command can seed a new active host from an encrypted snapshot.

`POST /v1/chat` streams newline-delimited JSON. Replies carry `delta`, `done`, `notice`, `approval`, and `error` events. `GET /v1/history` reads completed turns. The `/v1/voice` WebSocket accepts 16 kHz mono signed 16-bit little-endian PCM and sends transcript, reply, and WAV fragments. The iPhone opens this socket for Watch voice requests. Raw microphone frames are transient.

The app server and Ollama listen on loopback. Tailscale Serve relays HTTPS from the tailnet. The proxy asserts the requesting node's IP and login, which Jarvis checks against server configuration. Requests are limited per device. The app clients hold the server address and preferences. Provider credentials belong in the server environment.

Tool arguments are validated before execution. Reads and local additive operations can run immediately. An external or destructive action stores an exact proposal with a five-minute, device-bound approval. The server atomically claims the approval before dispatch and records the outcome in SQLite. Restored snapshots expire pending approvals.

Chats, facts, preferences, summaries, notes, and tool records reside in server storage. Explicitly approved free cloud fallback receives the single text prompt only after local generation fails and Google verifies billing is disabled for that API key's project. An encrypted backup is written to local folders chosen by the owner. A local OneDrive mirror can synchronize the ciphertext after setup.
