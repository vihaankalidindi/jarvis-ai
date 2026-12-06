# Career pipeline

Open **Career** in the signed-in Jarvis dashboard. The **Career pipeline** panel brings applications, deadlines, interview practice, and a sourced career roadmap into the same workspace.

## Run on your Mac

From the Jarvis checkout, use the same data directory, authenticator, and Tailscale settings as your existing dashboard. Start local Ollama first when you want resume or cover-letter drafts.

```sh
uv sync --locked --extra memory --extra bridge --extra planning
npm --prefix web ci
npm --prefix web run build
test -f config/jarvis.local.toml || cp config/jarvis.example.toml config/jarvis.local.toml
export JARVIS_CONFIG=config/jarvis.local.toml
JARVIS_DASHBOARD=1 uv run --no-sync python -m server
```

Open `http://127.0.0.1:8765` on the Mac or your existing private Tailscale URL on the iPhone. If you already enrolled Muse, include `JARVIS_MUSE=1` in your launch. For microphone practice, keep `JARVIS_VOICE_DIR` pointed at your local voice assets. [Dashboard enrollment and phone setup](DASHBOARD.md) · [Local voice setup](PLANNING.md#capture-search-and-email)

## Track a role and schedule a follow-up

Select **New application** to enter the organization, role, dates, contact, and notes. You can also select **Track role** on an imported posting. Open that role to edit its stage or set a private follow-up reminder. The reminder appears in **Reminders** and uses the existing private alert delivery. A new time updates a pending reminder for that role. [Private alerts](DASHBOARD.md#reminder-alerts)

**Application updates** shows matching status records and email summaries with their source and age. When a fresh email clearly reports a stage, Jarvis offers it for review. Selecting the stage records your choice and its source in the role history. Exact snapshots are applied once. You can correct the stage in the application form.

## Prepare application materials and practice interviews

In **Materials**, choose a tracked role with a job description. Paste the relevant experience you want Jarvis to use, select resume or cover letter, and generate a local draft. The keyword report lists exact terms and selected phrases from the posting that appear in the text. Review the draft, edit it, and save a version. Earlier versions remain available. The keyword report is a text comparison. Check that the final draft accurately represents your experience.

**Interviews** has technical and behavioral question banks for security and risk work. With local speech configured, **Play question** reads the prompt with Piper and **Record answer** transcribes your reply with Whisper. You can type your answer or append another recording before submitting. **Get feedback** highlights ideas the rubric recognizes and suggests topics to cover.

## Check deadlines and explore the roadmap

**Deadlines** tracks applications, scholarships, career fairs, and recruiting seasons. Add the official source URL and the reported date. Open **Source** to compare the date with the official page, then confirm your check in the dashboard. Verification follows that exact date and source. Updated dates require a new check. Fresh career deadlines imported from Muse also appear in **Today**.

**Roadmap** starts with student experience and internships, then covers early-career security work, management, and executive responsibility. Use the provider pages to check current certification eligibility. [NIST NICE Framework](https://www.nist.gov/nice/framework) · [CompTIA Security+ objectives](https://assets.ctfassets.net/82ripq7fjls2/6TYWUym0Nudqa8nGEnegjG/efe4d00ab0b7980a594b83edf67db802/CompTIA_Security__SY0-801_Exam_Objectives__2.0_.pdf) · [ISC2 CISSP requirements](https://www.isc2.org/Certifications/CISSP/CISSP-Experience-Requirements) · [ISACA CISM requirements](https://www.isaca.org/credentialing/cism/get-cism-certified)

## Data and permissions

The Career panel reads `job_posting`, `application_status`, `email_summary`, and `career_deadline` through the DataBroker. Grant each type only to the Muse source you use for it. A career deadline is a title, category, organization, aware due timestamp, and clean official URL. Muse can return one from an explicitly approved fetch request. [Muse setup](MUSE_SETUP.md#connect-muse-after-reviewing-the-mock)

Viewing the pipeline is READ. Tracker edits, reviewed stage changes, local reminders, and material drafts are DRAFT. Draft generation uses the configured local Ollama model with the selected role description and the experience you enter. The audit log contains operation metadata. Use the normal approval flow for outside actions. [Security](../SECURITY.md) · [Limits](LIMITS.md)

## Try the sample workflow

```sh
uv run --no-sync python -m scripts.demo_development
```

The demo runs both modules against disposable data, first with local inputs and then with sample records through the mock Muse client. A local model fixture supplies the demo's resume text. [Skills and study guide](SKILLS.md)
