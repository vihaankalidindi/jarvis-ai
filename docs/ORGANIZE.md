# Time, focus, and relationships

Open **Organize** in the signed-in Jarvis dashboard. **Time & focus** reads approved calendar and coursework snapshots and proposes protected study or action blocks. **Relationships** keeps private contact context, follow-ups, event preparation notes, and message drafts.

## Start on your Mac

From the repository root, use your existing dashboard and Muse enrollment. If this is your first time, follow [dashboard setup](DASHBOARD.md) and [Muse setup](MUSE_SETUP.md).

```sh
brew install uv node
uv sync --locked --extra memory --extra bridge --extra planning
npm --prefix web ci
npm --prefix web run build
test -f config/jarvis.local.toml || cp config/jarvis.example.toml config/jarvis.local.toml
uv run --no-sync python -m server.muse_setup init
JARVIS_CONFIG=config/jarvis.local.toml JARVIS_DASHBOARD=1 JARVIS_MUSE=1 uv run --no-sync python -m server
```

In `config/jarvis.local.toml`, set `[briefing] timezone = "America/Chicago"` or your current time zone. Open `http://127.0.0.1:8765` on the Mac, sign in, and choose **Organize**. Use your private tailnet dashboard address from an enrolled iPhone.

For a disposable sample that uses no accounts or live calendar, run:

```sh
uv run --no-sync python -m scripts.demo_organize
```

The command runs both a local contact flow and a five-record mock Muse sync against the signed-in API. It checks event/coursework/grade display, source labels, contact enrichment, saved draft, and approval before a reminder or calendar addition.

## Calendar and coursework

Grant an enrolled Muse source read/write scope for `calendar_event`, `assignment`, `grade`, and `contact_interaction` as appropriate. Muse sends only approved data requested by `/muse/wants`. Put exams in `assignment` with their due time and a clear exam title. `grade` records track scores, and `contact_interaction` records can update a saved contact's last-contact date. The [Muse instructions](MUSE_INTEGRATION.md) contain the payload rules. The DataBroker resolves imported snapshots and the UI shows their source and freshness.

Focus suggests up to five 75-minute blocks over the next week, at 9:00, 11:00, 14:00, or 16:00 in your configured time zone. A block needs an unfinished assignment or open action. It avoids imported events and starts in the future. Review a suggestion before Jarvis creates a real event. Imported events can be up to 14 days ahead; the view shows the first 100 of each record type.

**Read connected calendar** uses the server's direct Calendar tool for the next seven days. On a Mac, set `JARVIS_APPLE_BRIDGE` to your existing EventKit helper path. For a private CalDAV calendar, configure `JARVIS_CALDAV_URL`, `JARVIS_CALDAV_USER`, and `JARVIS_CALDAV_PASSWORD` on the server. See [automation setup](../README.md#automation-tools). The direct calendar can be read even before a Muse sync, while focus suggestions use the brokered snapshots. Keep calendar credentials on the server.

## Relationships and approvals

Add a contact with how you met, interests, reciprocal help, and career fair notes. Select that contact to update the context, plan a thank-you or reconnect, and write a LinkedIn, thank-you, or informational interview draft. Contact records, follow-ups, and drafts use the encrypted bridge store. Drafts stay local; the panel has no send button. Mark a follow-up done when you have acted on it.

**Review reminder** and **Review calendar addition** create exact, one-use approval proposals. Jarvis performs the action only after the signed-in owner approves it. The existing server audit records READ, DRAFT, and ACT metadata without message bodies. The calendar and reminder tools require a configured target to perform a real device action. Review any proposed date, title, and account before approving.

The Organizer has no automatic calendar edits, messaging, or contact imports from a real account. A real Muse sync, EventKit/CalDAV target, and phone installation need testing on your devices.
