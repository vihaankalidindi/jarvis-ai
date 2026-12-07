# Review and run the Muse Bridge

## Installed Mac app

Open **Jarvis → Sources**. The installed app initializes Muse Bridge and its private inbox on first launch; no terminal setup is needed. In **Connect a source**, choose a name and select exactly the record types Muse may send and read. Task scope and financial reads require separate choices. Confirm to create the connection, then choose **Copy token and Muse instructions**. Paste those instructions into Muse's private connection settings and set its sync routine to every 30 minutes. The credential lives in the Mac Keychain and is copied only when you request it. If Muse runs on another device, set the server address to Jarvis's private Tailscale URL in the same screen.

Use **Sources** to review freshness, wants, rejected records, and proposed Muse tasks. Each connection has controls to pause, resume, rotate, revoke, and forget its imported records. The **Setup** Control Center lets you open the local inbox, choose the knowledge folder, and configure Tailscale access and encrypted backups. Muse's own login and sync routine still have to be set inside Muse because Jarvis cannot authorize itself to control a separate app.

## Advanced source setup

Run the disposable mock on your Mac from the repo root. It starts the normal Jarvis server on loopback with a temporary database and synthetic records. It checks targeted sync, retry behavior, and task claims.

```sh
uv sync --locked --extra memory --extra bridge
uv run --no-sync python -m scripts.mock_muse
```

## Set up your server

Use the same `JARVIS_CONFIG` and data directory as your dashboard. Install the browser build and enroll your dashboard authenticator using the [dashboard guide](DASHBOARD.md). Initialize the bridge and launch with it enabled.

```sh
export JARVIS_CONFIG=config/jarvis.example.toml
uv run --no-sync python -m server.muse_setup init
npm --prefix web ci
npm --prefix web run build
JARVIS_DASHBOARD=1 JARVIS_MUSE=1 JARVIS_MEMORY=1 uv run --no-sync python -m server
```

Open **Sources** in the signed-in dashboard. It shows connection and type counts, freshness, wants, rejected records, task reviews, and paste import. Use Refresh to see the latest sync. The web paste preview uses the local model for free text and validates the result before you save it.

The Mac stores the encryption key and enrolled source credentials in Keychain. The database retains token hashes and AES-GCM-encrypted record bodies, provenance, and task instructions. Back up your data and preserve the corresponding Keychain entry so the encrypted rows can be restored.

For a Linux loopback test set `JARVIS_MUSE_DEV=1`. This stores the disposable bridge key in the selected data directory with owner-only permissions. The server blocks that mode when Tailscale access is configured.

## Connect Muse after reviewing the mock

Set up HTTPS and the device allowlist using the [Tailscale dashboard steps](DASHBOARD.md#install-on-your-iphone). Enroll a source with just the types you want it to submit. This example grants writes and access to the wants manifest.

```sh
uv run --no-sync python -m server.muse_setup issue muse \
  --write calendar_event,job_posting,note
```

Add `--tasks` if you want this source to pick up tasks you approve in the dashboard. Add `--read note` only if the client needs to read existing notes. A source can also be issued with read scope alone. Financial reads require an explicit financial type in `--read` and `--financial-reads`.

Provide the token through Muse's private credential setting. Give Muse the [instructions and 30-minute routine](MUSE_INTEGRATION.md). The API accepts appends, patches, deletions of the source's own records, and claimed task results. Requests from revoked devices and tokens are rejected. Each approved task exposes one immutable instruction to its claimed source. Data from Muse and the inbox is passed to the agent as untrusted tool output.

## Import from a file or phone

The Mac watches `~/Jarvis/inbox/`. Set `JARVIS_MUSE_INBOX` to use a different dedicated folder. Write a complete file and place it into the inbox. JSON accepts envelopes or a batch. CSV uses `type` and `dedupe_key` columns alongside the payload fields in the schema. Markdown and UTF-8 text become documents. The PDF extractor reads embedded text and Tesseract reads JPEG and PNG screenshots.

```sh
brew install tesseract
```

Accepted originals go to `processed/`. A rejected file gets a sanitized receipt in `rejected/` and the original stays in the inbox for you to inspect. Keep the folder private. Import limits are 4.2 MB per file and 20 records per JSON or CSV file. Image OCR and PDF extraction run locally.

To add a Share Sheet shortcut, issue a separate manual writer on the Mac.

```sh
uv run --no-sync python -m server.muse_setup issue phone-share --kind manual --write note
```

1. In Shortcuts, create **Share to Jarvis**, enable **Show in Share Sheet**, and accept Text.
2. Add **Current Date**, then **Format Date**. Use ISO 8601 with a time zone offset.
3. Add **Get Contents of URL**. Use `POST https://YOUR_JARVIS_HOST/ingest/share` and headers `Authorization: Bearer YOUR_CAPTURE_TOKEN` and `Content-Type: application/json`. Here the capture token is the `phone-share` bridge token from the command above.
4. Set the request body to JSON. Substitute the **Shortcut Input** and **Formatted Date** variables below. Keep the token in the private shortcut.

```json
{
  "title": "Shared note",
  "text": "Shortcut Input",
  "captured_at": "Formatted Date"
}
```

Jarvis builds and validates the standard ingest envelope. Retries with the same formatted timestamp, title, and text return the same record. The earlier Siri quick capture shortcut uses its own text endpoint. [Capture shortcut](DASHBOARD.md#quick-capture-from-siri)

## Review and maintain sources

Edit your private `data/muse-policy.json` or point `JARVIS_MUSE_POLICY` at your settings. The sample shows per-type TTL, priority, and wants filters. Direct pulls require an enabled type, an expired grace period, and a registered connector. [Sample policy](../config/muse-policy.example.json)

```sh
uv run --no-sync python -m server.muse_setup wants muse
uv run --no-sync python -m server.muse_setup rotate muse
uv run --no-sync python -m server.muse_setup revoke muse
```

The wants command writes a generated `docs/MUSE_WANTS.md` under your private data directory. Sources also has an Export wants button. Review quarantine messages before resuming a paused source. [Generated mock example](MUSE_WANTS.md)

To erase a source's records, task rows, and grants, use `uv run --no-sync python -m server.muse_setup forget muse --confirm muse`. This retains payload-free audit receipts and leaves your original inbox files and encrypted backups in your control.
