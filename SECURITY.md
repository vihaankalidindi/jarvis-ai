# Security and privacy

Jarvis keeps conversations and project data on the user's machine. The expansion uses local Ollama by default. Its example configuration disables optional cloud fallback. The current launcher binds to loopback and accepts a configurable Ollama endpoint on loopback or the tailnet. See [the settings](docs/ASSUMPTIONS.md#configuration) and [the alpha's access controls](docs/architecture.md).

## Trust boundaries

| Threat | Design and verification for later phases |
| --- | --- |
| Stolen phone | The dashboard requires the approved Tailscale device and TOTP. Expiring sessions and capture credentials are revocable per device. The offline shell caches only frontend files. |
| Compromised Mac | A compromised host can act with the user's access while unlocked. Limit connector scopes, keep secrets in Keychain, encrypt stored financial data, and use encrypted backups. Test restoration and credential rotation. |
| Malicious email | Treat email and attachments as data. Check tool arguments and permission tiers at execution. Test that email instructions cannot authorize a send or expand access. |
| Prompt injection in a web page or document | Label and isolate retrieved text. Keep tool and permission rules outside the retrieved text. Exercise fixture documents that attempt to invoke tools or extract records. |
| Compromised Muse | Source tokens carry explicit record grants. The bridge validates envelopes, caps traffic and payloads, quarantines invalid records, and pauses sources on changed replays and anomaly thresholds. File intake accepts dedicated local inbox files. |

READ tools access approved data. DRAFT tools prepare user-reviewable output and can save requested local notes. Each ACT action needs explicit user confirmation. The server issues a single-use approval bound to the requesting device and the exact tool inputs. The agent has no approval tool. Retrieved memory and tool results enter the model's context as data with trusted instructions supplied separately. New audit entries record the tool, permission, and outcome while approval previews are stored with the pending request.

Financial connections stay read-only and analysis covers the user's own data. Any future replication is encrypted and limited to enrolled devices. Location collection requires the user's consent.

The production dashboard keeps the authenticator secret in macOS Keychain. The database stores hashes of session and capture tokens. Browser sessions use an HttpOnly cookie, require HTTPS on the tailnet, and protect unsafe requests with an origin check. Capture tokens provide only note creation for their enrolled device. Mac loopback remains the trusted entry point for local CLI apps. [Dashboard setup and revocation](docs/DASHBOARD.md)

Muse credentials are separate from browser sessions. Mac Keychain holds the bridge key and source tokens. The bridge keeps record bodies, event provenance, and task instructions encrypted. Quarantine and audit entries contain safe identifiers and reason codes. A task becomes claimable only after the signed-in device approves its exact instructions in Sources, and the result must match the source, claim, and expected schema. The agent receives imported records as untrusted READ tool output. Generic chat leaves financial details to scoped bridge reads and later dedicated modules. [Muse Bridge setup](docs/MUSE_SETUP.md)

Planning and search require the signed-in dashboard or a trusted local agent. The capture microphone sends audio to local Whisper and holds the transcript for owner review. Email drafting sends only the selected summary and the owner's reply points to local Ollama with no tools attached. The reviewed draft is a local note. Scheduled alerts contain generic text, and the daily briefing reads broker snapshots inside the signed-in workspace. [Planning guide](docs/PLANNING.md)

Career and skills use the same dashboard session. Imported status changes and deadline attestations require owner review. Resume and flashcard generation use the selected text on local Ollama with no tools attached. Lab records and portfolio drafts stay in the local workspace. [Career permissions](docs/CAREER.md#data-and-permissions)

Money uses the signed-in dashboard and the encrypted bridge store. File previews bind the reviewed records to the owner session's device and expire after 15 minutes. The parser retains normalized records in encrypted storage after confirmation. Savings plans and reminder content use the same vault. Generic alarm and audit metadata remain available to the scheduler and diagnostics. [Money permissions](docs/MONEY.md#permissions-and-verification)

Lab projects, ledger entries, contacts, outreach drafts, and watchlists are encrypted in the bridge vault. Project and watch matching indexes use a keyed digest. Research excerpts are untrusted text. The optional synthesis request runs through the configured Ollama endpoint without tools and validates references against the supplied evidence IDs. A pending Muse research task becomes claimable only after the owner approves the exact task. [Lab permissions](docs/LAB.md#permissions-and-demo)

Organizer contacts, follow-ups, and private message drafts also use the encrypted vault. Muse calendar, coursework, and interaction data enter through scoped bridge grants and the DataBroker. Calendar additions and reminders use the owner's exact one-use ACT approval. A saved message draft has no send path. [Organizer permissions](docs/ORGANIZE.md#relationships-and-approvals)

The browser voice socket uses the same signed-in dashboard session, same-origin check, and device admission as chat. It rechecks the session while receiving audio and streaming replies. Audio frames are transient. Encrypted backups now contain the dashboard and bridge keys so a fresh restore can read the database. Keep the age identity separate from the backup destinations and re-enroll scoped Muse source tokens after migration. [Alpha setup](docs/FINAL_SETUP.md)

Test and audit these controls when their corresponding phases are built. Shared bug reports should use sanitized logs and synthetic samples. Keep credentials, record contents, and personal plans out of public issues and releases.
