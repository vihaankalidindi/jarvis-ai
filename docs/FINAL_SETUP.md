# Jarvis 0.3.0 Alpha: full Mac setup

This is an **alpha** build. `Jarvis-0.3.0.pkg` installs **Jarvis.app**, with the complete private dashboard, local British voice, memory search, and prebuilt Mac Calendar and Reminders helper. Open Jarvis from Applications; first-run progress and the login key appear in its window. Muse Bridge, the local inbox, and the Control Center are included. The source setup below also supports Muse Bridge and Organizer data imports. Run Jarvis on the M4 Pro Mac first. Native iPhone and Watch builds and OS permissions need checks on your own devices.

## Install the Mac app

Download `Jarvis-0.3.0.pkg` from the [0.3.0 Alpha release](https://github.com/vihaankalidindi/jarvis-ai/releases/tag/v0.3.0). Install it, then open **Jarvis** from Applications. First launch downloads missing local runtime, model, and speech files. Add the displayed login key to an authenticator, choose **Open Jarvis**, and sign in with its six-digit code. Voice is the initial Chat mode. Allow microphone access and choose **Start listening** to speak. Open **Setup** for the Control Center. Choose your models, Mac actions, individual assistant tools, Tailscale devices, and encrypted backup folders there. Open **Sources** to create a Muse connection, select its allowed record types, and copy the integration instructions to Muse. The menu bar icon also offers the knowledge folder picker, login key, and logs. Quit Jarvis from that icon when you want to stop its local services.

The package is unsigned; macOS may require **System Settings → Privacy & Security → Open Anyway**. The package is Apple silicon only. The source setup below is for advanced integrations and development.

## Advanced source setup

From the Jarvis repository on the Mac:

```sh
brew install uv node ollama age
uv python install 3.12
uv sync --locked --extra memory --extra bridge --extra planning --extra voice
npm --prefix web ci
npm --prefix web run build
test -f config/jarvis.local.toml || cp config/jarvis.example.toml config/jarvis.local.toml
ollama pull qwen3:8b
ollama pull nomic-embed-text
uv run --no-sync python -m scripts.install_voice data/voice
JARVIS_CONFIG=config/jarvis.local.toml uv run --no-sync python -m server.dashboard_setup enroll
JARVIS_CONFIG=config/jarvis.local.toml uv run --no-sync python -m server.muse_setup init
```

Save the authenticator setup key shown by enrollment in Apple Passwords or another authenticator you control. The bridge encryption key stays in macOS Keychain. The sample TOML disables cloud fallback and uses Ollama on loopback. In a separate terminal, start Ollama with cloud disabled:

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 ollama serve
```

Start Jarvis in the repository terminal. Keep both terminals open, or arrange your own local background service after the first successful test.

```sh
JARVIS_CONFIG=config/jarvis.local.toml JARVIS_DASHBOARD=1 JARVIS_MUSE=1 \
  JARVIS_MEMORY=1 JARVIS_VOICE_DIR="$PWD/data/voice" \
  uv run --no-sync python -m server
```

Open `http://127.0.0.1:8765`, sign in, and choose **Setup**. Its five steps check the local model, speech files, Muse Bridge, and tailnet configuration and explain backups. In **Chat**, **Voice** is the initial mode. Choose **Start listening**, allow microphone access, then say “Jarvis” followed by your question. The browser listens only while this page is open and listening is on. Choose **Text** to type. Voice, transcription, and speech synthesis run on your server.

If Ollama restarted during an update, check `curl --fail http://127.0.0.1:11434/api/tags`, then restart the Jarvis command above. The server's `curl --fail http://127.0.0.1:8765/healthz` should return `{"status":"ok"}` before opening the dashboard.

## Models on the 24 GB M4 Pro

Start with `qwen3:8b`. Pull `gpt-oss:20b` for planning and `devstral:24b` for code only after the basic flow works. The router's small vision route is `qwen2.5vl:7b`. Keep Ollama's cloud option disabled. The larger models use most of the available unified memory; keep `OLLAMA_NUM_PARALLEL=1`, start at a 4096-token context, and avoid loading multiple large models at once. `gpt-oss:20b` and `devstral:24b` may swap or run slowly on this Mac depending on other apps and quantization. If that happens, leave the fast model as the default. [Model routes](../README.md#model-routing)

```sh
ollama pull gpt-oss:20b
ollama pull devstral:24b
ollama pull qwen2.5vl:7b
```

Measure the model you actually installed, without any cloud requests:

```sh
uv run --no-sync python -m scripts.benchmark_local --model qwen3:8b
ollama ps
```

The benchmark prints wall time and generation tokens per second for a short local request. It does not judge answer quality. Keep at least several gigabytes free for models, speech files, and SQLite backups.

## Phone, Muse, and backup

Use [dashboard and iPhone setup](DASHBOARD.md#install-on-your-iphone) for the Tailscale host, approved device addresses, and tailnet-only HTTPS Serve. The phone PWA shares the Mac's history and tools. Background wake listening is unavailable in mobile browsers; open the PWA and start listening. The native Watch client still needs a paired-device build and test. Keep all credentials on the server.

Use [Muse setup](MUSE_SETUP.md) to issue scoped source tokens. Give Muse [its integration instructions](MUSE_INTEGRATION.md) after you approve the source scopes. `python -m scripts.mock_muse` is a disposable bridge test that uses synthetic data.

Create two existing destination folders, one on your external drive and optionally one in the local OneDrive mirror. Keep the age identity outside both destinations. The archive contains a consistent SQLite snapshot, the private TOML file when supplied, bridge policy, and the server's dashboard and bridge keys. Copies in the destinations are encrypted. Rotate or re-enroll Muse source tokens after a restore, because source credentials are not exported from Keychain.

```sh
age-keygen -o "$HOME/jarvis-backup-key.txt"
age-keygen -y "$HOME/jarvis-backup-key.txt"
uv run --no-sync python -m scripts.backup create \
  --data data --config config/jarvis.local.toml \
  --recipient AGE_PUBLIC_RECIPIENT \
  --destination "/Volumes/Backup/Jarvis" \
  --destination "$HOME/OneDrive/Jarvis"
uv run --no-sync python -m scripts.backup restore \
  --archive /path/to/jarvis-backup.zip.age \
  --identity "$HOME/jarvis-backup-key.txt" --to data-restored
```

Restore uses a new directory and imports the encrypted bridge and authenticator keys into that directory's Keychain entries on the Mac. Start Jarvis with `JARVIS_DATA_DIR="$PWD/data-restored"` and `JARVIS_CONFIG="$PWD/data-restored/jarvis.local.toml"`, if the archive included the TOML file. The original data stays in place. Test a restore before scheduling nightly backups. The [backup section](../README.md#encrypted-backup-and-restore) has the macOS LaunchAgent and Windows/Linux scheduling commands.

## Final device checks

Run `uv run --no-sync pytest -q` and `npm --prefix web run build` on the source checkout. The [device checklist](device-checks.md) covers live Mac voice, EventKit, Tailscale phone access, Watch relay, and backup destinations. The CI suite uses fixtures for models, Muse, and speech, so those live device checks are still necessary for this alpha.
