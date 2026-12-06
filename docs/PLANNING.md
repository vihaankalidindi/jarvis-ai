# Goals, capture, and daily briefing

The private dashboard adds **Today**, **Goals**, and an inbox, search, and email workspace under **Capture**. These features share the existing SQLite database and device-bound sign-in.

## Run on your Mac

From the Jarvis checkout, install the locked dependencies and rebuild the web app. Use the same settings and data directory as your earlier dashboard. First-time users can enroll an authenticator using the [dashboard setup](DASHBOARD.md).

```sh
uv sync --locked --extra memory --extra bridge --extra planning
npm --prefix web ci
npm --prefix web run build
test -f config/jarvis.local.toml || cp config/jarvis.example.toml config/jarvis.local.toml
export JARVIS_CONFIG=config/jarvis.local.toml
JARVIS_DASHBOARD=1 uv run --no-sync python -m server
```

Keep any existing `JARVIS_DATA_DIR` and Tailscale settings in the same shell. Open `http://127.0.0.1:8765` on the Mac or the existing private Tailscale URL on your iPhone. Set `JARVIS_MUSE=1` in the launch command to use an enrolled bridge. Ollama is needed for chat and reply drafting. [Muse enrollment and source grants](MUSE_SETUP.md)

## Goals and reviews

In **Goals**, add a yearly objective for life, career, or wealth. Choose a measurable key result, such as practice sessions completed, with a starting value and a target. Create quarterly and weekly objectives with parents in the same area. The date selects the calendar period, with weeks starting on Monday. **Update progress** records the latest measurement and keeps the history for reviews.

Under **Actions**, add a task with its impact, effort, optional due date, and related goal. Mark one as a learning task to include it in Today. Complete, cut, and reopen actions here. **Reviews** shows measured progress, completed and overdue actions, low-impact candidates to cut, and upcoming work. Pick a week, month, or quarter and save your own review notes. **Decisions** stores your reasoning, expected outcome, and revisit date. Record what actually happened and what you learned when it comes due.

Objectives, actions, progress, reviews, and decisions are stored locally. Open `task` records from the DataBroker can also enter Today's rankings. Jarvis assigns those imported tasks neutral impact and effort until you file a local action with your own estimates.

## Capture, search, and email

- **Type** into Quick capture and select **Save note**. Open the new inbox item to review its suggested category and file it. Prefixes such as `Goal:`, `Task:`, `Note:`, and `Idea:` give exact categories. A few ordinary phrases also suggest a category. Goals and tasks open an editable form before filing.
- **Record** a capture with **Record note**, then **Stop recording**. Jarvis transcribes locally and puts the result in the text field for review before saving. Use Safari or Chromium on loopback or your private HTTPS address. For an install with local voice models already downloaded, start the server with `JARVIS_VOICE_DIR` pointing at that model directory. To install them, use the following commands and keep any other server environment variables from your normal launch.

  ```sh
  brew install portaudio
  uv sync --locked --extra memory --extra bridge --extra planning --extra voice
  uv run --no-sync python -m scripts.install_voice data/voice
  JARVIS_DASHBOARD=1 JARVIS_VOICE_DIR="$PWD/data/voice" uv run --no-sync python -m server
  ```

- **Share** text from another iPhone app or use the write-only **Tell Jarvis** Shortcut. Both land in the inbox with source and age. Refresh the inbox after the Shortcut completes. [Share Sheet setup](MUSE_SETUP.md#import-from-a-file-or-phone) · [Quick capture Shortcut](DASHBOARD.md#quick-capture-from-siri)
- **Search** local notes, saved conversations, notes and documents in project memory, and broker-imported `note` and `document` records. Search uses up to eight case-insensitive words and shows matching titles and excerpts. Import a document first using the [private inbox](MUSE_SETUP.md#import-from-a-file-or-phone).
- **Email** shows `email_summary` snapshots with sender, received time, source, and age. Open one, add the points you want to include, and select **Draft reply**. Your local fast Ollama model produces an editable preview. **Save reviewed draft** puts the text in local notes, where **Search** can find it. Refresh stale or conflicting snapshots before drafting.

`note`, `task`, and `idea` snapshots enter the inbox. The source stays traceable when you file a local copy. Imported bodies remain in the encrypted bridge store, and filing can copy selected content to local notes or goals. Enable `email_summary` write scope only for a source you trust to summarize approved email. [Source enrollment](MUSE_SETUP.md#connect-muse-after-reviewing-the-mock)

## Today and scheduled alerts

**Today** includes the Top 3 with a reason for each action, today's calendar, overdue and upcoming deadlines, a learning task, and recent news. Ranking weighs your impact rating, urgency, alignment to a current goal, and effort. Calendar, task, assignment, optional job closing dates, and news come through the broker as `calendar_event`, `task`, `assignment`, `job_posting`, and `news_item`. Each imported entry shows the source and age since it was fetched. Stale and conflicting records keep their labels and stay out of the Top 3. Open **Sources** to check the corresponding wants and sync health.

To set a daily and Sunday review time, add this table to your local TOML. Choose your timezone and use 24-hour wall time.

```toml
[briefing]
timezone = "America/Chicago"
daily_time = "07:30"
weekly_time = "17:00"
topics = ["cybersecurity", "risk", "regulation", "job market"]
```

Restart the server with the `planning` extra installed. Omit either time to disable that alert. The open dashboard receives the generic alert through the reminder stream. If you have a private self-hosted ntfy topic, set `JARVIS_NTFY_URL` in the launch environment to deliver it there too. The server must be running, and it catches up when started after the chosen time on the same day. Each daily or weekly preparation creates one alert for the period. iOS locked-screen delivery depends on your notification setup. [Private alerts](DASHBOARD.md#reminder-alerts)

## Verify with sample data

```sh
uv run --no-sync python -m scripts.demo_planning
```

The command uses disposable data. It first creates a local goal and spoken-style capture, then runs a separate workspace populated through the mock Muse client. It tests the authenticated inbox, filing, document search, reviewed drafts, goal progress, a review, and the briefing. The draft generator uses a local test fixture in the demo.

The model can call the typed `planning_today`, `planning_review`, `capture_search`, and `capture_email` READ tools. `capture_item` writes a requested inbox draft. Local edits and reviewed draft saves use DRAFT. Jarvis audits operations and results with identifiers and counts. Outside actions still go through the existing per-action approval flow. APScheduler is free, MIT-licensed, and optional when alerts are disabled. [Limits](LIMITS.md) · [Security](../SECURITY.md)
