# Jarvis

**ALPHA RELEASE · 0.3.0.** The Mac package installs **Jarvis.app** with the private dashboard and an in-app Control Center for Muse, models, automations, Tailscale, and encrypted backups. It also includes the approved AI orb, a local British voice profile, memory search, and approval-gated plan actions. Live Mac, iPhone, and Watch integrations still require device verification. [Full Mac setup](docs/FINAL_SETUP.md) · [Device checks](docs/device-checks.md)

Jarvis is a local voice and text assistant. FastAPI owns the conversation history, model routing, memory, and approvals. Ollama runs on the same machine. The terminal and Apple clients stream replies, and the Apple Watch relays through the iPhone. See the [architecture and data flow](docs/architecture.md).

The chief-of-staff alpha source build includes daily briefings, planning, career and skills, the private Muse Bridge, Money, Income Lab, Intelligence, and **Organize** for calendar and relationships. The dashboard now has voice and text modes plus a setup checklist. [Full Mac setup](docs/FINAL_SETUP.md) · [Organize](docs/ORGANIZE.md) · [Lab](docs/LAB.md) · [Money](docs/MONEY.md) · [Career](docs/CAREER.md) · [Skills and study](docs/SKILLS.md) · [Planning](docs/PLANNING.md) · [Dashboard](docs/DASHBOARD.md) · [Phase review](docs/PHASES.md)

## Mac setup installer

Download `Jarvis-0.3.0.pkg` from [Jarvis 0.3.0 Alpha](https://github.com/vihaankalidindi/jarvis-ai/releases/tag/v0.3.0). It installs the native Mac app with the full private dashboard built in. Use the [source setup](docs/FINAL_SETUP.md) for advanced Muse Bridge and backup configuration.

On an Apple silicon Mac running macOS 14 or later, open `Jarvis-0.3.0.pkg`, complete the installer, and open **Jarvis** in Applications. The app prepares local Python, speech, memory dependencies, and Ollama on first launch. It reuses installed models and downloads any missing ones; a fresh setup can download about 6.5 GB. The Calendar and Reminders helper and encrypted backup tools are prebuilt in the package, so Xcode Command Line Tools are not required.

If you installed the earlier alpha, **Jarvis Setup.app** may still be in Applications. Open the new **Jarvis.app**; the installer leaves the older app in place until you remove it yourself.

When first launch finishes, add the displayed login key to Apple Passwords or another authenticator and choose **Open Jarvis**. Enter the six-digit code in the app. The dashboard starts in voice mode; allow Mac microphone access, choose **Start listening**, say “Jarvis, say hello,” and pause. Choose **Text** to type instead. Jarvis runs its local services while the app is open; quitting the app stops them. The menu bar icon has **Show Login Key**, **Open Logs**, and **Quit Jarvis**. Keep the login key private; it is stored in a mode-0600 file for that run and in macOS Keychain.

Open **Setup** in Jarvis to choose or remove its read-only knowledge folder, manage models and Mac actions, admit Tailscale devices, and schedule encrypted backups. Open **Sources** to create and manage Muse connections. Changes that affect local services restart from the app. The menu bar icon also offers the knowledge folder picker. Jarvis can list that folder and read UTF-8 text files under 48 KB inside it. Its local notes, saved memory, and imported data can add context. It does not gain general access to your Mac or the web from this choice.

The installer is unsigned. If macOS blocks its first launch, go to **System Settings → Privacy & Security → Open Anyway** after attempting to open it. Use the same macOS confirmation if prompted when opening Jarvis. Jarvis stores its managed runtime and local data in `~/Library/Application Support/Jarvis`. The app uses a private loopback address; it does not open a browser.

To rebuild the installer on a Mac from this source directory, run `npm --prefix web ci`, `npm --prefix web run build`, then `python3.12 -m scripts.build_macos_pkg Jarvis-0.3.0.pkg`. It uses Apple's built-in Swift compiler and packaging tools. The installed app does not need Node or Xcode Command Line Tools.

Alpha builds start with `0`. Increase the middle number for a larger alpha release and use the last number for small updates and bug fixes. The first installer baseline was `0.1.0`, its payload fix was `0.1.1`, the chief-of-staff source build was `0.2.0`, the bundled interface update was `0.2.2`, the native app packaging fix was `0.2.3`, and the in-app connection controls are `0.3.0`.

## Milestone 1 status

- **Implemented**. A Python 3.12 server, one-turn terminal chat, and streamed output.
- **Verified on Linux**. Nine tests passed. A real `qwen3:8b` answer reached the terminal in pieces through FastAPI and Ollama.
- **Verified on Mac**. The user confirmed the text-chat device test passed. The Windows desktop check is tracked separately.
- **Cost and data**. Python, FastAPI, HTTPX, Pydantic, Uvicorn, and Ollama use their free, open-source distributions. Qwen3 8B weights use the Apache 2.0 license. Basic setup downloads about 5.2 GB of model weights. Jarvis uses local Ollama by default and saves chat history on its server. The Ollama startup commands below disable its cloud features.

## Milestone roadmap

Development checks followed this order. The supported Apple SDK builds and live device checks are listed separately from workspace verification.

| Milestone | Status | What you can try when it passes |
| --- | --- | --- |
| 1. Server and text chat | Passed on Mac and Linux. | Ask a question in the terminal and see a streamed answer from local Ollama. |
| 2. Model routing | Routing and fallback tests passed. Mac model runs pending. | Send a coding or reasoning question to the appropriate local model. Use an eligible free-tier fallback when the local models are insufficient. |
| 3. Voice pipeline | Local audio-to-audio and custom wake-word tests passed. Mac microphone test pending. | Say “Jarvis” on the Mac with listening enabled, ask a question aloud, and hear the reply while it generates. Wake-word detection, transcription, and speech synthesis run locally. |
| 4. Automation tools | Real model approval flow and a local CalDAV fixture passed. EventKit account tests pending. | Read your calendar, create reminders, run timers, take notes, and work with files in approved folders. Destructive and external actions require confirmation, and each tool call goes in the local audit log. |
| 5. Mac app | Swift source and history API checked. Xcode build pending. | Use a SwiftUI menu bar app and window with voice and text modes, conversation history, approval prompts, and settings. |
| 6. iPhone app | Swift source and tailnet admission checked. iPhone test pending. | Use Jarvis remotely over Tailscale and receive reminders and updates on your phone. |
| 7. Apple Watch app | Swift source and relay protocol checked. Paired Watch test pending. | Ask from your wrist, see live transcription, and hear the answer through the iPhone relay. Start an ask from a watch complication. |
| 8. Memory and backups | SQLite vector search and encrypted restore passed. Scheduled drive and OneDrive runs pending. | Inspect and edit Jarvis’s SQLite memory, search it by meaning, and restore a nightly encrypted backup with one command. The backup destinations can be a local OneDrive mirror and an external drive. |
| 9. Smart home, Messages, and apps | Approval and command-argument tests passed. Live Mac action checks pending. | Approve HomeKit actions, send messages through the Mac, and run app actions through AppleScript or Shortcuts. |

## Windows 11 desktop

Install Python 3.12 and Ollama from PowerShell if needed. Open a new PowerShell window after installing so the commands are on your `PATH`.

```powershell
winget install --exact --id Python.Python.3.12
winget install --exact --id Ollama.Ollama
```

**PowerShell A** — If the Ollama tray app started automatically, quit it from the notification area before starting the local server with these settings. Keep this window open.

```powershell
$env:OLLAMA_HOST = "127.0.0.1:11434"
$env:OLLAMA_NO_CLOUD = "1"
$env:OLLAMA_NUM_PARALLEL = "1"
ollama serve
```

**PowerShell B** — Open PowerShell in the `jarvis` project directory. Download `qwen3:8b`, install the Python dependencies in a virtual environment, and start Jarvis. Keep this window open too.

```powershell
$env:OLLAMA_HOST = "127.0.0.1:11434"
ollama pull qwen3:8b
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m server
```

**PowerShell C** — From the same project directory, run the terminal client. The text should appear in pieces. The first request can take longer while Ollama loads the model.

```powershell
.\.venv\Scripts\python.exe -m clients.terminal "Explain why the sky is blue in three sentences."
```

Omit the quoted question to enter it interactively. To see GPU and CPU usage while the model is loaded, run the following in PowerShell C.

```powershell
$env:OLLAMA_HOST = "127.0.0.1:11434"
ollama ps
```

## Apple silicon Mac

Install Python 3.12 and Ollama using Homebrew. The official installers are also available. If the Ollama app is already running, quit it before using `ollama serve`. [Homebrew](https://brew.sh/) · [Python for macOS](https://www.python.org/downloads/macos/) · [Ollama for macOS](https://ollama.com/download/mac)

```sh
brew install python@3.12 ollama
```

**Terminal A** — Keep Ollama running in this window.

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 ollama serve
```

Continue with the shared macOS and Linux commands below.

## Linux desktop

On Ubuntu 24.04 x86-64, install Python 3.12 with `venv` and unpack the official Ollama build into your user directory. If you already have Ollama running as a system service, stop that instance before starting the foreground command below.

```sh
sudo apt update
sudo apt install python3.12 python3.12-venv curl zstd
mkdir -p "$HOME/.local/share/jarvis/ollama"
curl -fL https://ollama.com/download/ollama-linux-amd64.tar.zst \
  -o "$HOME/.local/share/jarvis/ollama/ollama-linux-amd64.tar.zst"
tar --zstd -xf "$HOME/.local/share/jarvis/ollama/ollama-linux-amd64.tar.zst" \
  -C "$HOME/.local/share/jarvis/ollama"
```

**Terminal A** — Keep Ollama running in this window.

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 \
  "$HOME/.local/share/jarvis/ollama/bin/ollama" serve
```

## Shared macOS and Linux commands

**Terminal B** — Open a terminal in the `jarvis` project directory. The first line adds the Linux installation location to `PATH` if it exists. Keep the server running in this window.

```sh
if [ -x "$HOME/.local/share/jarvis/ollama/bin/ollama" ]; then
  export PATH="$HOME/.local/share/jarvis/ollama/bin:$PATH"
fi
OLLAMA_HOST=127.0.0.1:11434 ollama pull qwen3:8b
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m server
```

**Terminal C** — From the same project directory, ask a question.

```sh
.venv/bin/python -m clients.terminal "Explain why the sky is blue in three sentences."
```

## Model routing

On the Mac, pull the specialized models while Ollama is running.

```sh
ollama pull gpt-oss:20b
ollama pull devstral:24b
ollama pull qwen2.5vl:7b
.venv/bin/python -m clients.terminal --intent reasoning "Compare two plans for backing up a laptop."
.venv/bin/python -m clients.terminal --intent code "Write a Python function that parses a date."
```

On Windows, pull the 7B code and vision models. Reasoning requests use `qwen3:8b` and identify the limitation in a notice.

```powershell
ollama pull qwen2.5-coder:7b
ollama pull qwen2.5vl:7b
.\.venv\Scripts\python.exe -m clients.terminal --intent code "Write a Python function that parses a date."
```

The API accepts an optional `intent` of `auto`, `fast`, `reasoning`, `code`, or `vision`. Attach a base64 JPEG or PNG in `image` to use the local vision model. Use **Attach JPEG or PNG** in the Mac and iPhone text view, or this terminal command. The `done` event gives the model that generated the reply.

```sh
.venv/bin/python -m clients.terminal --image whiteboard.png "Summarize this whiteboard."
```

### Optional free Google fallback

Use a dedicated Google project with billing disabled and no billing account attached. Enable the API Keys, Cloud Billing, and Gemini APIs as applicable. The short-lived OAuth verifier token needs permission to look up the API key and read its project's billing info. Set `JARVIS_GEMINI_API_KEY` and `JARVIS_GOOGLE_VERIFIER_TOKEN` only in the server process environment. Configure the key for the Gemini API and leave billing disabled for the project.

Use `--allow-free-cloud` for each approved terminal request. Jarvis tries local models first. If local text generation fails before returning an answer, Jarvis looks up the key's project and checks its billing status before sending the prompt. A missing or expired credential, a linked billing account, or an unverified status closes this route. Google receives only the approved text on a generation call. The reply identifies any free cloud answer.

## Voice on the Mac

Install PortAudio and the voice dependencies from the project directory.

```sh
brew install portaudio
.venv/bin/python -m pip install -r requirements.txt -r requirements-voice.txt
.venv/bin/python -m scripts.install_voice data/voice
```

Restart Jarvis with the voice model directory. Leave the existing Ollama terminal running.

```sh
JARVIS_VOICE_DIR="$PWD/data/voice" .venv/bin/python -m server
```

In another terminal, run the following and grant microphone access if macOS prompts. Say “Jarvis, say hello in two short sentences” and pause. The voice pipeline uses faster-whisper and Piper with downloaded weights. The default wake detector recognizes the spoken word with local Whisper transcription.

```sh
.venv/bin/python -m clients.voice
```

The same setup works on Windows with `.\.venv\Scripts\python.exe` and `$env:JARVIS_VOICE_DIR = "$PWD\data\voice"` before starting the server. On Linux install `libportaudio2` for microphone and speaker access.

For a personalized openWakeWord detector, supply two folders of short 16 kHz mono 16-bit WAV clips. Put recordings of “Jarvis” in one folder and examples of background audio and similar words in the other. Run the commands below and restart the server. Training uses your recordings locally.

```sh
.venv/bin/python -m pip install onnx scipy scikit-learn requests
.venv/bin/python -m pip install --no-deps openwakeword==0.6.0
.venv/bin/python -m scripts.install_voice data/voice --wake-features
.venv/bin/python -m scripts.train_wake data/voice ./jarvis-clips ./background-clips
```

The custom detector uses ONNX. On Linux the optional openWakeWord wheel's dependency metadata also lists TFLite, which this setup leaves out because it only uses ONNX on Python 3.12. The regular speech pipeline remains available with the voice requirements alone.

## Automations

Jarvis saves notes, reminders, timers, approvals, and audit entries in `data/jarvis.sqlite3`. Set `JARVIS_DATA_DIR` on the server to choose another local directory. Set `JARVIS_FILE_ROOTS` to the folders you approve for text reads and directory listings. Use colons between paths on macOS and Linux and semicolons on Windows.

For Apple Calendar and Reminders on the Mac, compile the EventKit helper from the project directory. Use the full Xcode installation or Apple's Command Line Tools. Grant the calendar and reminders permissions when macOS prompts.

```sh
mkdir -p data/bin
swiftc -swift-version 5 -parse-as-library -target arm64-apple-macos14.0 \
  clients/macos/AutomationBridge.swift \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist \
  -Xlinker "$PWD/clients/macos/AutomationBridge-Info.plist" \
  -o data/bin/jarvis-automation
JARVIS_APPLE_BRIDGE="$PWD/data/bin/jarvis-automation" \
  JARVIS_VOICE_DIR="$PWD/data/voice" .venv/bin/python -m server
```

For a self-hosted CalDAV calendar, install `caldav` into the server environment and set `JARVIS_CALDAV_URL`, `JARVIS_CALDAV_USER`, and `JARVIS_CALDAV_PASSWORD` there. Use a private IP, a local address, or a tailnet hostname. Configure a single target calendar in that account to enable event creation. Jarvis uses its local scheduler for reminders when the EventKit helper is absent.

```sh
.venv/bin/python -m pip install caldav==2.2.6
.venv/bin/python -m clients.terminal "What is on my calendar tomorrow?"
.venv/bin/python -m clients.terminal "Remind me tomorrow at 5 p.m. to call Alex."
.venv/bin/python -m clients.terminal --approve APPROVAL_ID
.venv/bin/python -m clients.terminal --audit
.venv/bin/python -m clients.terminal --alarms
```

The reminder request returns a summary and a one-time approval ID. Check the title and time before confirming. IDs expire after five minutes. Use `--deny APPROVAL_ID` to decline. Use `.\.venv\Scripts\python.exe` for these commands on Windows.

## Native Apple apps

Install Xcode 26 on the Mac and launch it once to install the platform SDKs. Generate the project from this directory with XcodeGen, a free open-source build tool. The Mac app uses local signing.

```sh
brew install xcodegen
xcodegen generate --spec clients/project.yml --project clients
xcodebuild -project clients/Jarvis.xcodeproj -scheme JarvisMac -configuration Debug -derivedDataPath "$PWD/data/xcode" build
open data/xcode/Build/Products/Debug/JarvisMac.app
```

Start Jarvis with `JARVIS_VOICE_DIR` set. In the Mac window, choose **Start listening**, grant microphone access, then say “Jarvis” and your question. Use the **Voice / Text** toggle for typing and choose **Enable reminder alerts** from the menu bar if you want local timer notifications. Settings select the server, model route, and voice. To install the second Piper voice, run `.venv/bin/python -m scripts.install_voice data/voice --amy`.

### Tailscale and the iPhone

Sign the server and iPhone into your personal tailnet. Enable MagicDNS and HTTPS Certificates in the Tailscale DNS settings. Use the server's full `.ts.net` hostname and each allowed device's Tailscale IP from the admin console. Configure Jarvis's HTTPS proxy on its host. [Tailscale Serve](https://tailscale.com/kb/1312/serve)

```sh
tailscale status
tailscale serve --bg --https=443 http://127.0.0.1:8765
tailscale serve status
```

Add these settings to the server environment or its `data/config.json`. Replace the sample hostname, login, and addresses with your own. Keep the configured destination HTTPS port limited to the exact device addresses in your tailnet grants. Existing broader grants covering that port must also be narrowed for the network ACL to enforce the allowlist. Jarvis additionally checks the proxy-provided login and device IP and rate limits each device.

```json
{
  "JARVIS_TAILNET_HOST": "jarvis.example.ts.net",
  "JARVIS_TAILNET_LOGIN": "you@example.com",
  "JARVIS_TAILNET_DEVICES": "100.90.0.1,100.90.0.2"
}
```

```json
{
  "grants": [{"src": ["100.90.0.1", "100.90.0.2"], "dst": ["100.90.0.3"], "ip": ["tcp:443"]}]
}
```

Restart Jarvis. On the Mac, run `open clients/Jarvis.xcodeproj`, select a free personal development team for `JarvisPhone`, `JarvisWatch`, and `JarvisAsk`, then run the phone scheme on your connected iPhone with Developer Mode enabled. If Xcode requires unique bundle IDs, change the three iPhone and Watch IDs together in `clients/project.yml`, including `WKCompanionAppBundleIdentifier`, then regenerate. Personal-team builds require periodic re-signing.

In the iPhone app settings, enter `https://` followed by the configured `.ts.net` hostname. Try a text prompt while the phone is away from your Wi-Fi with Tailscale connected. Enable reminder alerts in the app. The phone polls while it's open and schedules local notifications for known alarms. iOS decides when to run background refresh. Small text questions can use the iOS 26 on-device Foundation Model after a network failure if Apple Intelligence is available.

### Apple Watch

Run the `JarvisWatch` scheme on the paired Watch from Xcode. Keep Jarvis active on the phone for the first relay test. On the Watch, choose **Start listening**, grant microphone access, and say “Jarvis” with your question. The Watch relays microphone audio to the iPhone, which talks to the server. Watch for the transcript as you speak and listen for the spoken reply. Add the **Ask Jarvis** complication to a compatible face for a one-tap question.

## Semantic memory

Install `sqlite-vec`, download the local embedding model, and set `JARVIS_MEMORY` to `1` in `data/config.json` or your server environment. Restart Jarvis. Use Homebrew Python 3.12 on the Mac so SQLite extension loading is available.

```sh
.venv/bin/python -m pip install -r requirements-memory.txt
ollama pull nomic-embed-text
.venv/bin/python -m clients.memory add preference "I prefer concise replies."
.venv/bin/python -m clients.memory list
.venv/bin/python -m clients.memory search "How long should replies be?"
.venv/bin/python -m clients.memory summarize
.venv/bin/python -m clients.memory edit 1 preference "I prefer examples with short replies."
.venv/bin/python -m clients.memory delete 1
```

Choose `fact`, `preference`, or `summary` when saving a record. Edit and delete commands return an approval ID for review. Use `clients.terminal --approve APPROVAL_ID` to apply the specific change. Jarvis brings up to three local memory matches into the next prompt as context.

## Encrypted backup and restore

Put the private age identity somewhere you control outside the backup destinations. Use the printed `age1…` public recipient in unattended jobs. All destination directories must exist before you run the job. Choose your mounted external drive and, if you want OneDrive synchronization, a folder in your local OneDrive mirror. Jarvis writes encrypted files to those local paths. The archive includes a consistent SQLite snapshot, an optional private TOML configuration, bridge policy, and the dashboard and bridge keys when configured. Keep the age identity secure; anyone with it can decrypt those server secrets.

```sh
brew install age
age-keygen -o "$HOME/jarvis-backup-key.txt"
age-keygen -y "$HOME/jarvis-backup-key.txt"
uv run --no-sync python -m scripts.backup create --data data --config config/jarvis.local.toml \
  --recipient AGE_PUBLIC_RECIPIENT \
  --destination "/Volumes/Backup/Jarvis" --destination "$HOME/OneDrive/Jarvis"
```

On Windows install age with `winget install --exact --id FiloSottile.age`. On Ubuntu use `sudo apt install age`. Replace the destination paths with the actual local folders on your server. To schedule 2 a.m. backups on macOS, generate and load a LaunchAgent from the project directory.

```sh
mkdir -p "$HOME/Library/LaunchAgents"
uv run --no-sync python -m scripts.backup launchd --data data --config config/jarvis.local.toml \
  --recipient AGE_PUBLIC_RECIPIENT \
  --destination "/Volumes/Backup/Jarvis" --destination "$HOME/OneDrive/Jarvis" \
  --plist "$HOME/Library/LaunchAgents/local.jarvis.backup.plist"
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.jarvis.backup.plist"
```

On Windows, from the project directory, fill in the recipient and destination paths before registering the daily job.

```powershell
$jarvisBackupArgs = '-m scripts.backup --age "C:\path\to\age.exe" create --recipient AGE_PUBLIC_RECIPIENT --destination "E:\Jarvis" --destination "C:\path\to\OneDrive\Jarvis"'
$jarvisBackupAction = New-ScheduledTaskAction -Execute "$PWD\.venv\Scripts\python.exe" -Argument $jarvisBackupArgs -WorkingDirectory "$PWD"
$jarvisBackupTrigger = New-ScheduledTaskTrigger -Daily -At 2am
Register-ScheduledTask -TaskName JarvisBackup -Action $jarvisBackupAction -Trigger $jarvisBackupTrigger
```

On Linux use `crontab -e` to add a nightly command with the paths and recipient for your server.

```cron
0 2 * * * cd /path/to/jarvis && .venv/bin/python -m scripts.backup --age /usr/bin/age create --recipient AGE_PUBLIC_RECIPIENT --destination /mnt/backup/Jarvis --destination /path/to/OneDrive/Jarvis
```

Restore into a new directory with one command. Then set `JARVIS_DATA_DIR` to that directory when starting Jarvis. Point your clients at the same active server to share its conversation and memory.

```sh
uv run --no-sync python -m scripts.backup restore --archive /path/to/jarvis-backup.zip.age \
  --identity "$HOME/jarvis-backup-key.txt" --to data-restored
```

The restore command imports the bridge and authenticator keys into the destination's macOS Keychain entries. Start Jarvis with `JARVIS_DATA_DIR` pointing to the restored directory and `JARVIS_CONFIG` pointing to its restored `jarvis.local.toml`, when included. Re-enroll or rotate Muse source tokens after restoring to a new Mac. [Full restore walkthrough](docs/FINAL_SETUP.md#phone-muse-and-backup)

## Messages, HomeKit, and Mac apps

Run the active server on the Mac for these actions. Sign into Messages locally, and create the HomeKit and app shortcuts you want Jarvis to run in the Mac Shortcuts app. Keep each shortcut limited to the action named in its approval. Add these keys to `data/config.json` and restart Jarvis. Replace the examples with your own exact shortcut names and app bundle IDs.

```json
{
  "JARVIS_MESSAGES": "1",
  "JARVIS_MAC_APPS": ["com.apple.Notes"],
  "JARVIS_SHORTCUTS": ["Start Focus"],
  "JARVIS_HOME_SHORTCUTS": ["Living Room Lights Off"]
}
```

Try an app action first. The server returns the exact app, shortcut, or recipient and message for you to review. Choose **Approve** in an app or use the terminal approval command. macOS prompts for Automation access when needed. The action and its outcome appear in the audit log.

```sh
.venv/bin/python -m clients.terminal "Open the Mac app com.apple.Notes."
.venv/bin/python -m clients.terminal --approve APPROVAL_ID
.venv/bin/python -m clients.terminal --audit
```

For an iMessage, provide the exact text and the recipient's international phone number or iMessage email. For a smart-home action, request a configured HomeKit shortcut by name and review the preview before confirming. Jarvis records whether the command ran. Messages and HomeKit report actual delivery and device state in their own apps.

## Tests and troubleshooting

Run the unit tests from the project directory. They use simulated Ollama responses and require no running server or model download. Install `requirements-memory.txt` and `age` to include semantic memory and encrypted restore tests.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

```sh
.venv/bin/python -m unittest discover -s tests -v
```

- **Jarvis unreachable** — Check PowerShell B or Terminal B. `http://127.0.0.1:8765/healthz` returns `{"status":"ok"}` once FastAPI is running.
- **Ollama unreachable** — Check PowerShell A or Terminal A. Keep `ollama serve` running on `127.0.0.1:11434`.
- **Missing model** — Run `ollama pull qwen3:8b` against that local Ollama instance.
- **Address already in use** — A local process is already listening. Check for an existing Jarvis server or Ollama tray app before starting a second instance.

## Chat API

`POST /v1/chat` accepts a JSON object with a `prompt` field containing up to 8,000 characters. A successful request opens an `application/x-ndjson` stream. Each line contains one event.

```json
{"type":"delta","text":"The sky looks blue"}
{"type":"delta","text":" because air scatters blue light."}
{"type":"done","model":"qwen3:8b"}
```

An `error` event with a `message` field ends the stream if generation fails. Invalid prompts get HTTP 422 before the stream opens. The default context window is 4,096 tokens, and the server includes recent completed chat turns when storage is enabled. See the [device and service checks](docs/device-checks.md) for the remaining acceptance runs.
