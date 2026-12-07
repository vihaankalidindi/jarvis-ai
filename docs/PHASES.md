# Chief-of-staff phase review

This public review records the chief-of-staff roadmap and each completed phase. The original alpha milestones are in the [project README](../README.md#milestone-roadmap). A private project prompt is kept only in local checkouts.

## Phase 0 — foundation

| Requirement | Review |
| --- | --- |
| Repo scaffold | `core/`, sample configuration, and a locked Python 3.12 development environment sit alongside the existing server and clients. |
| Session handoff | `AGENTS.md` gives the development commands and review workflow. `PROMPT.md` preserves the full plan. |
| CI | GitHub Actions installs the lockfile, validates settings, checks formatting and types, and runs the Python suite. |
| Configuration | Typed TOML and environment settings support a configurable private Ollama endpoint, loopback server, data path, and optional cloud fallback. |
| Docs skeleton | The root `SECURITY.md` models the named threats. Assumptions and limits are documented separately. |

### Verification on Linux

- All 50 Python tests passed, along with the lockfile, Ruff, mypy, and example settings checks.
- The server started with a test TOML file and created its SQLite database. The terminal client received a reply from a local Ollama fixture.
- The installer built and extracted successfully with the configuration module in its payload. The private plan stayed in the checkout.
- The GitHub Actions workflow is ready to run on GitHub. This review ran its checks locally.

## Phase 1 — local agent

| Requirement | Review |
| --- | --- |
| Agent and Ollama | The server streams text, sends completed tool observations back to Ollama, and continues through multiple model requests. The configured fast and planning routes are active. |
| Permissions | READ and DRAFT tools run locally. ACT tools wait for a single-use approval bound to the device and exact inputs. Timers that schedule notifications use ACT. The first approval pauses the turn. |
| Memory | Profile, goal, note, and short document records live in the existing SQLite store. Local vector search and the chat context can be scoped to a project. The CLI can inspect, edit, and delete records. |
| Audit | The local append-only log records requests, approval decisions, and outcomes with their permission tier. Older alpha entries are preserved. |
| Terminal | The CLI streams replies, shows approval previews, accepts approval or denial, and reads project memory and audit history. See the [terminal guide](AGENT.md). |

### Verification on Linux

- All 61 Python tests passed. Ruff, mypy, dependency lock, and sample configuration checks passed.
- Live `qwen3:8b` read a note, saved its next step, and answered through the terminal. It proposed a timer that executed once after explicit approval.
- Live `nomic-embed-text` search returned the selected project record and the agent used it to answer a project question.
- The test installer extracted successfully and its bundled launcher imported the agent. Planning-model selection used fixtures. See [limits](LIMITS.md) for target-device checks and Phase 1 scope.

## Phase 2 — private dashboard

| Requirement | Review |
| --- | --- |
| Installable dashboard | React, TypeScript, Vite, and Tailwind provide Chat, Capture, and Reminders views. Chat streams over WebSocket, accepts JPEG and PNG photos, and shows pending approvals after reload. A service worker caches the offline shell. |
| Tailscale and sign-in | The server binds to loopback for Tailscale Serve and requires a TOTP browser session on the tailnet. macOS Keychain holds the authenticator seed. Sessions can be revoked by device. |
| Quick capture | The dashboard saves local notes. An iOS Shortcut can use a revocable, device-bound capture token. The endpoint accepts an idempotency key for safe retries. |
| Reminders | Due reminders appear live. The optional self-hosted ntfy publisher sends a generic notification on the local network. Instant locked-screen iOS delivery requires an Apple relay. |

### Verification on Linux

- The 72 Python tests passed. They covered session binding, sign-in limits, approval protection, revocation, capture retries, and private ntfy publishing.
- A Playwright test covered desktop and phone-sized layouts, sign-in, streamed chat, vision routing, quick capture, a timer approval after reloading, and the offline shell.
- The normal server startup and credential CLI worked with the built dashboard. Live local `qwen3:8b` streamed through the authenticated socket.
- Test the real iPhone install and macOS Keychain enrollment on the target devices using the [dashboard guide](DASHBOARD.md).

## Phase 3 — Muse Bridge

| Requirement | Review |
| --- | --- |
| Ingest and schemas | A scoped HTTP API publishes 19 typed record contracts, supports batches and retries, and stores records and provenance encrypted. Quarantine contains safe reason codes and suspicious sources pause for review. |
| Freshness and wants | The DataBroker resolves source priority, age, and conflicts. The conditional wants manifest lists only missing or stale data, and the owner can export it as Markdown. A direct connector needs an explicit policy and grace period. |
| Task outbox | The Sources screen shows pending and settled tasks. The consumer can claim a task only after the owner approves its exact text. A claim is limited to its source, deadline, and result type. |
| Delivery and visibility | HTTP, scoped MCP, and the local watched inbox share validation. The dashboard previews pasted text, shows per-source freshness, and lets the owner review quarantines and tasks. A phone can submit the same envelope through a scoped Shortcut. |

### Verification on Linux

- All 87 Python tests passed, with Ruff, mypy, and the dependency lock check.
- The disposable mock ran through the normal server and cleared three wants. Exact retries produced duplicates, and task delivery required an approved claim.
- The browser test exercised the signed-in mobile Sources screen, task approval, a mock result, and paste preview and save.
- The official MCP SDK connected and read scoped fixture data. The normal server watched the drop folder and imported a local Tesseract screenshot. Python tests exercised PDF, CSV, Markdown, and JSON intake.

### Phase 3 handoff

After reviewing Phase 3, use the [setup guide](MUSE_SETUP.md) to enroll your Muse source. Paste the [Muse instructions](MUSE_INTEGRATION.md) into Muse and start with the provided 30-minute sync routine. First Keychain enrollment and real Muse access are target-device checks.

## Phase 4 — Goals, capture, and daily briefing

| Requirement | Review |
| --- | --- |
| Goals and leverage | Goals cover life, career, and wealth with yearly, quarterly, and weekly periods. Key results have measurable targets and progress history. The Top 3 ranks open actions by impact, urgency, goal alignment, and effort. |
| Reviews and decisions | Weekly reviews and monthly and quarterly retrospectives show progress, stalled work, candidates to cut, and upcoming actions. The decision journal keeps reasoning, expectations, revisit dates, and outcomes. |
| Capture and search | Text, microphone recordings, Shortcuts, and Share Sheet text land in an inbox. Jarvis suggests a category and the owner files the item. Search covers local notes, conversations, and imported documents. Email summaries support editable local reply drafts. |
| Briefing and alerts | Today shows ranked actions, the calendar, deadlines, a learning task, news, and data health. The DataBroker supplies imported items with source and freshness labels. APScheduler can queue a daily briefing and Sunday review alert for the private dashboard or a configured ntfy topic. |
| Permissions and audit | Signed-in owners can review and save local drafts. The agent tools have typed READ or DRAFT schemas. Audit entries record operation metadata, and outside actions use the existing confirmation flow. |

### Verification on Linux

- All 100 Python tests passed. They covered rankings, historical reviews, filing retries, broker freshness, local draft generation, and scheduler deduplication across a daylight-saving change.
- Both Playwright scenarios passed. The planning scenario ran at desktop and phone widths and exercised microphone capture, filing, goal progress, quarterly review, decisions, search, and reply editing. The legacy dashboard scenario still exercised the timer approval and Muse outbox.
- The normal server launcher loaded a TOML schedule and queued an alert. Piper generated sample audio, faster-whisper transcribed it through the authenticated API, and the capture was saved in the inbox.
- The disposable demo ran once with local input and once with 11 sample records imported by the mock Muse client. The existing Phase 3 sync demo also passed.

### Phase 4 handoff

Run `uv run --no-sync python -m scripts.demo_planning` from the locked environment. Use the [planning guide](PLANNING.md) to try **Today**, **Goals**, and **Capture** on the Mac. Alert times are opt-in. Real Muse enrollment, iPhone microphone permission, and locked-screen alert delivery remain target-device checks.

## Phase 5 — Career, skills, and portfolio

| Requirement | Review |
| --- | --- |
| Career pipeline | Track applications and contacts, edit stages, review matched Muse status and email snapshots, and set private follow-up reminders. Stage history preserves source and time. |
| Career materials and practice | Generate local resume and cover-letter previews, compare posting keywords, and save edited versions. Practice original technical or behavioral questions by text or local speech. The career roadmap links to current provider references. |
| Deadlines | Track applications, scholarships, career fairs, and recruiting seasons. Verification records the owner's review of the exact official source and date. Today includes brokered career deadlines. |
| Skills and home lab | Track skill levels and evidence, compare them against role templates, and manage lab objectives, milestones, and a build log. Generate editable README, write-up, blog, and portfolio drafts from the project record. |
| Certification study | Make cards from pasted notes or imported records, review due cards with spaced repetition, and take quizzes from the saved definitions. |
| Data and permissions | Imported records come through the DataBroker. The signed-in dashboard shows source and age. Read tools and local draft actions have typed schemas and metadata-only audits. |

### Verification on Linux

- All 109 Python tests passed. They covered import replay, stage changes, exact deadline verification, follow-up rescheduling, draft versions, skill evidence, lab plan edits, and card review dates.
- All four Playwright scenarios passed. The new scenarios exercised the career and skills panels on desktop and phone widths, including question playback, microphone input, project edits, portfolio drafts, and spaced repetition.
- The local and mock Muse demos passed. The mock run used seven synthetic records through the authorized ingest API. Phase 3 and Phase 4 demos still passed.
- Local `qwen3:8b` generated a cover letter through the signed-in draft flow. The API saved the reviewed version and generated a flashcard from a free-form note.
- Local Piper spoke a practice question through the signed-in API. Faster-whisper transcribed a test answer and the interview rubric returned feedback.

### Phase 5 handoff

Run `uv run --no-sync python -m scripts.demo_development` from the locked environment. Open **Career** and choose **Career pipeline** or **Skills & portfolio** on your Mac. Real Muse sync and speech permissions on your Apple devices are target-device checks. [Mac setup](CAREER.md) · [Skills and study](SKILLS.md)

## Phase 6 — Private Money Dashboard

| Requirement | Review |
| --- | --- |
| Read-only ingestion | The signed-in owner can review and save CSV, OFX, and QFX statements. The same report reads four typed Money records through the Muse Bridge and DataBroker. Exact reimports keep one copy. |
| Cash flow and savings | The dashboard shows net worth, income, spending by category, savings rate, subscription candidates, and linked or manually tracked savings goals. Currency totals stay separate. |
| Investments | Holdings, allocation, net contributions, and quote timestamps are visible with their sources. Three compound-growth illustrations use owner-entered rates and contributions. |
| Private reminders | The owner reviews and schedules one-time or recurring alerts for contributions, tax dates, accounts, and emergency savings. Notifications contain a generic title and prompt to open Jarvis. |
| Privacy and scope | Financial payloads and private goal and reminder details are encrypted at rest. Typed owner operations have metadata-only audits. Statements and Muse snapshots are the supported sources for this build. |

### Verification on Linux

- All 123 Python tests passed. Coverage includes duplicate imports, confirmed previews, quote freshness, accounting and projection arithmetic, encrypted storage, and private notifications.
- The production dashboard built and all five Playwright scenarios passed. The Money scenario checked calculations, the projection slider, statement review, and goal and reminder controls at desktop and phone widths.
- The Money demo verified equivalent reports from synthetic CSV and OFX statements and 16 mock Muse records. Both runs checked savings progress, projection values, and scheduled alerts.

### Phase 6 handoff

Run `uv run --no-sync python -m scripts.demo_money` from the locked environment. Use **Money** in the Mac's signed-in dashboard. Start with the local statement workflow or enroll Muse following the existing bridge guide. The real Muse sync and Mac and iPhone setup use the target devices. [Mac setup and demo](MONEY.md) · [Bridge setup](MUSE_SETUP.md)

## Phase 7 — Income Lab and Market & Intelligence

| Requirement | Review |
| --- | --- |
| Idea pipeline | The owner captures an idea or reviews a Muse suggestion. The six-factor rubric shows each weight and ranks scored projects. The starter ideas include written scope, liability, and tax considerations. |
| Experiments and revenue | Hypotheses, low-cost tests, success metrics, observed results, and decisions live with each project. The ledger combines local records and scoped snapshots to calculate net income, effective hourly rate, and estimated runway. |
| CRM and outreach | Projects hold leads, statuses, and follow-up dates. Outreach is saved as an editable private draft. |
| Briefings and watchlists | **Today** schedules a private briefing alert and uses active company, role, topic, and industry watches to rank dated news. Weekly trends show current and previous counts with source links and ages. |
| Cited research | Research organizes source-reported facts, estimates, opinions, and news with individual citations. Ollama can add a labeled interpretation. Muse source gathering uses the existing exact-task approval and claim flow. |
| Privacy | Lab records and private research notes use the encrypted bridge store. The signed-in operations carry READ or DRAFT permissions and metadata-only audits. Muse task release requires ACT approval. |

### Verification on Linux

- All 130 Python tests passed. They cover weighted scoring, ledger overlap, runway, revision conflicts, source dates and freshness, citation validation, and approved task returns.
- Six browser scenarios passed, including editing an experiment, saving an outreach draft, opening dated watch signals, reading a cited brief, and reviewing an exact Muse request on a phone-sized view.
- The Lab demo passed with local entries and separately with synthetic brokered Muse snapshots. The mock received a task after approval and returned a dated research note.
- The synthesis handler passed with an Ollama test fixture. Live `qwen3:8b` hit the Linux worker's memory limit while loading. The retries loaded the model and timed out during inference. The API returned the cited brief in those cases.

### Phase 7 handoff

Run `uv run --no-sync python -m scripts.demo_lab` from the locked environment. Open **Lab** for both workspaces and **Today** for the scheduled briefing. Real Muse enrollment and private alert delivery on the target iPhone remain device checks. [Mac setup and demo](LAB.md)

## Phase 8 — Time, Calendar & Focus and Network & Relationships

| Requirement | Review |
| --- | --- |
| Calendar and coursework | The private Organizer reads typed `calendar_event`, `assignment`, and `grade` records through DataBroker and shows source freshness. A direct server calendar read supports configured EventKit or CalDAV. |
| Focus | Seven-day, 75-minute suggestions use the configured time zone, open actions or unfinished coursework, and imported calendar conflicts. Each calendar addition waits for exact owner approval. |
| Relationship context | Encrypted contacts store how people met, interests, reciprocal help, event notes, and next contact. Imported interaction data adds last contact and source. Contact updates use revision checks. |
| Follow-ups and drafts | The owner tracks and completes thank-you, reconnect, and event-preparation follow-ups. A reminder requires exact ACT approval. LinkedIn, thank-you, and informational interview text stays as a local draft. |
| Data and privacy | Brokered inputs come from scoped Muse records. The UI shows source and freshness, private records are encrypted, and READ/DRAFT/ACT operations leave metadata-only audits. |

### Verification on Linux

- The disposable Organizer demo passed with local records and a separate five-record mock Muse sync, including approved calendar and reminder actions.
- All 132 Python tests passed, including conflict-free focus, source attribution, encrypted drafts, revision checks, follow-up completion, and one-use approval. Ruff, mypy, and all disposable demos passed.
- The production dashboard built and all seven Playwright scenarios passed, including the desktop and phone-sized Organizer flow.

### Phase 8 handoff

Run `uv run --no-sync python -m scripts.demo_organize` from the locked environment. Open **Organize** on your Mac after following [Mac setup](ORGANIZE.md). Real Muse enrollment, the direct calendar target, and iPhone access remain target-device checks.

## Phase 9 — Voice, setup, backups, and performance

| Requirement | Review |
| --- | --- |
| Browser voice | Chat starts in Voice mode, with a visible Text toggle. A user starts listening, then the browser sends microphone frames to the signed-in server. The server uses local Whisper, streams text, and returns Piper WAV fragments. The existing wake detector or local Whisper recognizes “Jarvis.” |
| Security | The voice socket uses the dashboard session, same-origin and tailnet admission, and periodic session rechecks. Actions still use exact one-use approvals visible in Chat. |
| Setup | The signed-in Setup checklist reports local Ollama, model, voice file, Muse Bridge, and tailnet readiness without returning credentials. The Mac guide lists each command and the iPhone and Muse handoffs. |
| Backup | The encrypted backup includes SQLite, an optional TOML configuration, bridge policy, and available server encryption/authenticator keys. Restore creates a new data directory and imports keys into Keychain on macOS. The separate Muse source tokens need re-enrollment. |
| Mac performance | A loopback-only Ollama benchmark reports wall time and generation rate for an installed model. The setup guide explains model selection and context/parallel limits for the 24 GB M4 Pro. |
| Alpha packaging | Version 0.2.0 is an alpha. The macOS setup package covers the local voice/text assistant; the complete chief-of-staff dashboard follows the documented source setup. Native client and real hardware tests remain device checks. |

### Verification

- All 139 Python tests passed, including signed-in voice, session revocation, loopback-only benchmarking, and encrypted restore of private keys and TOML. Ruff, mypy, the locked dependency check, configuration validation, and all disposable demos passed.
- The production PWA built and all eight Playwright scenarios passed. The voice scenario used synthetic microphone audio and confirmed a spoken wake request, transcript, streamed reply, and local audio playback.
- A 0.2.0 Apple silicon installer built on Linux with the free `macospkg` tool. Its XAR table of contents, direct gzip-cpio payload, component version, and 135 installed files were inspected. macOS installation and native app builds remain device checks.

### Phase 9 handoff

Use [full Mac setup](FINAL_SETUP.md) for the source build, voice mode, and restore test. Run the [device checklist](device-checks.md) for live Mac, iPhone, Watch, EventKit, and backup destination checks. The phase roadmap is complete after these alpha checks; later work should use a new reviewed plan.

## Alpha 0.2.1 review — bundled interface and voice

- The Apple silicon package carries a native Jarvis.app with the built private dashboard, its assets, and the approved blue AI logo. First launch provisions local speech, vector memory dependencies, a memory search model, and Keychain authenticator enrollment. The EventKit helper is prebuilt in the package. The app opens the dashboard in its own window and lets the owner approve one read-only knowledge folder from the menu bar icon.
- Jarvis uses the local Kokoro British male voice by default, with Piper alternatives. It is a cinematic-inspired original profile, not a clone of the movie actor. The two Kokoro assets are checksum pinned and loaded only from local files at runtime.
- The agent can read, create, edit, and change the status of local plan actions. Every mutation creates a single-use approval with the proposed inputs shown before execution. Existing approvals remain in force for calendar, reminders, messages, apps, and home actions.
- Verification: 141 Python tests passed, 2 skipped; eight browser scenarios passed; Ruff, mypy, and the locked dependency check passed. The dashboard production build passed, the Kokoro model synthesized a playable 24 kHz WAV, and the unsigned package built with 150 payload files including the compiled interface and logo. Live macOS installation, microphone quality, permissions, iPhone, and Watch checks remain for the owner's devices.

The macOS release runner found three TypeScript import pairs that differed only by case (`Development`, `Lab`, and `Money`). The 0.2.1 tag did not produce a package. Version 0.2.2 renames the data modules to distinct names and rebuilds the package on macOS.

## 0.3.0 Alpha review

The installed app now starts Muse Bridge and exposes scoped enrollment, credential rotation and revocation, tool and Mac action permissions, local model downloads, private Tailscale admission, and age-encrypted backup and restore from its GUI. Live Tailscale, EventKit, and scheduled backup checks on the owner's Mac remain device-specific.
