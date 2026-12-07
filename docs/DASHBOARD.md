# Jarvis dashboard

Jarvis.app includes this dashboard in its own Mac window. It shares Jarvis's local conversation, tools, and approvals. It can stream a reply, send a photo to the local vision model, prepare a daily briefing, manage goals, and capture notes. The installed app's **Setup** Control Center manages models, automations, private device access, and encrypted backups; **Sources** manages Muse connections. The browser source build caches only its app shell for offline use. [Goals, capture, and daily briefing](PLANNING.md)

## Start on your Mac

The installed Mac app needs no terminal. The commands below are for developing from a source checkout. Quit Jarvis.app before starting a separate source server. To reuse the app's history and notes in a source run, set `JARVIS_DATA_DIR` to `~/Library/Application Support/Jarvis/data` before enrolling.

```sh
brew install node uv
uv sync --locked --extra memory
npm --prefix web ci
npm --prefix web run build
export JARVIS_CONFIG=config/jarvis.example.toml
uv run --no-sync python -m server.dashboard_setup enroll
```

Add the setup key printed by Jarvis to a time-based authenticator in Apple Passwords or another authenticator you already use. Enrollment stores the secret in this Mac's Keychain. Use a fresh six-digit code when you sign in.

Keep Ollama running with cloud access disabled. In the Jarvis terminal, start the dashboard server.

```sh
JARVIS_DASHBOARD=1 JARVIS_MEMORY=1 uv run --no-sync python -m server
```

Open `http://127.0.0.1:8765` on that Mac. Try a chat message, save a note in **Quick capture**, or ask Jarvis to start a timer. A timer starts only after you approve its proposed duration. The model menu selects Fast, Reasoning, or Coding. An attached JPEG or PNG selects the vision model. Download requirements and the optional project-memory model are in the [agent and terminal guide](AGENT.md).

## Install on your iPhone

Set up MagicDNS, HTTPS certificates, and a grant limited to your enrolled devices. Set `JARVIS_TAILNET_HOST` to the Mac's full `.ts.net` name, `JARVIS_TAILNET_LOGIN` to your Tailscale sign-in, and `JARVIS_TAILNET_DEVICES` to the comma-separated Tailscale IPs of your approved devices. These are the same settings used by the [alpha's Tailscale setup](../README.md#tailscale-and-the-iphone). Restart the dashboard server with the settings in its environment.

Run this on the Mac and open the private URL it reports in Safari on your Tailscale-connected iPhone. Sign in and use Safari's **Add to Home Screen** action to install the app. [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)

```sh
tailscale serve --bg --https=443 http://127.0.0.1:8765
tailscale serve status
```

The dashboard uses an expiring browser session tied to the admitted device. In dashboard mode, remote access to the earlier Jarvis API also requires that session. Use the PWA on your phone in this mode. Terminal and native clients on the Mac can keep using loopback. The source checkout can still run the earlier tailnet client setup by launching with `JARVIS_DASHBOARD=0`.

## Quick capture from Siri

On the Mac, issue a write-only capture token for your iPhone's Tailscale address. Replace `PHONE_TAILSCALE_IP` with the same device IP in your allowlist.

```sh
uv run --no-sync python -m server.dashboard_setup capture-token PHONE_TAILSCALE_IP
```

Create a private shortcut named **Tell Jarvis**. Add **Dictate Text**, then **Get Contents of URL** set to `POST https://YOUR_JARVIS_HOST/v1/dashboard/capture`. Add `Authorization` with the value `Bearer YOUR_CAPTURE_TOKEN`. Set the request body to JSON with one field named `text` containing the dictated text. The response contains the saved note's ID. Say “Hey Siri, tell Jarvis” to run the shortcut.

The token works only from its enrolled device and only for saving a local note. API clients can send an optional UUID in `request_id` to retry the same capture safely. If your phone is lost, remove it from the Tailscale allowlist and revoke its access on the Mac. Use the same `JARVIS_CONFIG` and data directory used for setup.

```sh
uv run --no-sync python -m server.dashboard_setup revoke-sessions PHONE_TAILSCALE_IP
uv run --no-sync python -m server.dashboard_setup revoke-capture PHONE_TAILSCALE_IP
```

## Reminder alerts

The dashboard receives live alerts while open. Where supported, **Enable device alerts** asks the browser to show a system notification for a reminder that becomes due while Jarvis is open.

For private push to ntfy subscribers, run your own ntfy server on the Mac. Configure it to listen on loopback and subscribe the client over your tailnet. The example uses a separate Tailscale Serve port for ntfy. Limit that port to your devices in the tailnet grant. Jarvis sends a generic reminder alert to the configured private topic. [ntfy installation](https://docs.ntfy.sh/install/) · [Tailscale Serve CLI](https://tailscale.com/docs/reference/tailscale-cli/serve)

```sh
brew install ntfy
ntfy serve --listen-http 127.0.0.1:2586
```

In another terminal, expose ntfy within your tailnet and run Jarvis with the publish URL. Use the same enrollment and data directory as before. Subscribe to the `jarvis-reminders` topic on `https://YOUR_JARVIS_HOST:8443`.

```sh
tailscale serve --bg --https=8443 http://127.0.0.1:2586
JARVIS_NTFY_URL=http://127.0.0.1:2586/jarvis-reminders \
  JARVIS_DASHBOARD=1 JARVIS_MEMORY=1 uv run --no-sync python -m server
```

Keep ntfy's upstream relay unset for local-only operation. Instant locked-screen delivery on iOS requires a relay connected to Apple Push Notification service. With local-only routing, use the open dashboard for immediate alerts. [ntfy on iOS](https://docs.ntfy.sh/config/#ios-instant-notifications)
