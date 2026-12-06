# Income Lab and Intelligence

Open **Lab** in the Jarvis Alpha dashboard. **Income Lab** tracks ideas, experiments, project finances, leads, and outreach drafts. **Intelligence** reads dated news and research notes, follows watchlists, and adds relevant articles to **Today**.

## Start on your Mac

Use the same Jarvis checkout, data directory, and Tailscale settings as your dashboard. If another Jarvis server is using port 8765, stop it before starting this one. Run these commands from the repo root.

```sh
brew install uv node
uv sync --locked --extra memory --extra bridge --extra planning
npm --prefix web ci
npm --prefix web run build
test -f config/jarvis.local.toml || cp config/jarvis.example.toml config/jarvis.local.toml
export JARVIS_CONFIG=config/jarvis.local.toml
uv run --no-sync python -m server.muse_setup init
```

For a first-time dashboard setup, run `uv run --no-sync python -m server.dashboard_setup enroll` and save the generated authenticator entry in your authenticator. Bridge initialization and dashboard enrollment use the Mac Keychain. [Dashboard enrollment](DASHBOARD.md#start-on-your-mac) · [Bridge setup](MUSE_SETUP.md)

Set the timezone and alert time in `config/jarvis.local.toml` to suit your schedule. This example schedules the daily briefing for 7:30 a.m. Central time and the weekly review for 5 p.m. on Sunday.

```toml
[briefing]
timezone = "America/Chicago"
daily_time = "07:30"
weekly_time = "17:00"
topics = ["cybersecurity", "risk", "regulation", "job market"]
```

```sh
JARVIS_DASHBOARD=1 JARVIS_MUSE=1 uv run --no-sync python -m server
```

Open `http://127.0.0.1:8765` on the Mac or your private dashboard address on an enrolled iPhone. **Today** shows the Top 3, calendar, deadlines, one learning task, and a short linked digest. Watchlist terms help rank the articles. The existing alert queue delivers a generic briefing notification while the dashboard is open or to a configured private ntfy subscriber. See the phone setup for delivery when iOS is locked. [iPhone setup](DASHBOARD.md#install-on-your-iphone) · [Private alerts](DASHBOARD.md#reminder-alerts)

## Track an income project

- Capture an idea manually, use one of the low-cost starting points, or copy an imported idea into the project form and review it. Score each factor from one to five. The weighted rubric gives market size 20%, your advantage 20%, time to first sale 15%, startup cost 15%, risk 10%, and career fit 20%. A high cost or risk score means lower cost or risk. Unscored projects appear after ranked projects.
- Write a hypothesis, the smallest useful test, and a success metric. Set a time or cash cap. Record the observed result before choosing to stop, pivot, or scale.
- Record receipts, expenses, or hours in the project ledger. The project can include Muse `revenue_entry` and `expense_entry` snapshots with its ledger label in `account_label` and the same currency. Give each project a unique ledger label within its currency. Equivalent entries from multiple sources are reconciled using the title, amount, kind, and posting day, with the local entry preferred. Separate identical entries from one source are preserved.
- The effective hourly rate divides recorded net income by recorded hours. The runway illustration divides the cash reserve you supply by the positive net burn over the last 30 days. It shows a value when both inputs are available. The project stays in its original currency, and source labels identify the data included in each report.
- Add leads and follow-up dates under **Leads & outreach**. Choose a lead, edit the proposed outreach, and save the draft for review. Check the scope, permissions, contract, liability, and tax obligations before taking on paid work. [IRS self-employment information](https://www.irs.gov/businesses/small-businesses-self-employed/self-employed-individuals-tax-center)

## Follow signals and build a cited brief

Add a watch for a company, role, topic, or industry. The weekly report counts matching imported news articles and observed job postings from Monday through today and shows the previous week's count. Open the dated sources to review the underlying snapshots. These counts describe the reports in Jarvis.

In **Intelligence → Research**, choose a company, market, or technology and enter a subject. Jarvis compiles cited facts as reported by sources, estimates, opinions, and relevant news or listings. Add a manual cited note with its publication date and URL. You can ask the configured local Ollama model to synthesize the excerpts. The app labels that interpretation separately and links each returned citation to its source note. The cited evidence is also available when Ollama is stopped.

To gather more material, choose an enrolled Muse source with task permission and the `research_note` write scope. Select **Prepare Muse request** and review the exact public research request in **Sources**. An approved source can claim it once and attach the result. Build the brief again after the result arrives. Daily news uses available `news_item` snapshots and research uses those snapshots, relevant `job_posting` records, and `research_note`. [Muse setup](MUSE_SETUP.md) · [Record and task instructions](MUSE_INTEGRATION.md)

## Permissions and demo

Reports are READ. Local projects, ledger entries, contacts, watchlists, and outreach drafts are DRAFT. Lab records are encrypted with the bridge key, and audits record operation metadata. A Muse request is released only after the owner approves its ACT task in Sources.

Run the disposable demo on the Mac or Linux development machine.

```sh
uv run --no-sync python -m scripts.demo_lab
```

The demo exercises a scored idea, an experiment decision, ledger calculations, a lead, and a saved outreach draft with synthetic data. It then uses mock Muse for all imported snapshots and demonstrates returning evidence after a simulated task approval.
