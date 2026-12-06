# Skills, portfolio, and home lab

Open **Career**, then **Skills & portfolio** in the signed-in dashboard. The **Skills**, **Home Lab**, and **Study** tabs share local project records and the existing Muse Bridge. [Mac setup and sample workflow](CAREER.md)

## Track skills and evidence

Choose a target role to see suggested skills and levels. Record a level from Unrated to Can lead, then attach evidence such as a project, certification, write-up, or coursework. Link a home lab project when it demonstrates the skill. Role templates cover internship, security analyst, risk analyst, and security lead goals. You can track additional skills alongside those templates.

## Plan a home lab project

Create a project with a title, defensive focus, and objective. You can start from a Muse note or document and edit the project plan afterward. Add dated milestones, mark them complete as you work, and record what you observed in the build log. A sample recovery project can record expected restore time, a completed integrity check, and the actual result.

In **Portfolio drafts**, generate a README, write-up, blog post, or portfolio page from the project record. Review the Markdown and save it as a local draft version. The results and evidence sections use the milestones and log entries you recorded.

## Study for a certification

Create a study plan with a certification or learning goal, optional target date, and notes. Select **Make flashcards** from pasted notes or a Muse-imported `note` or `document`. Term-and-definition lines such as `RTO: The target time to restore a service` become cards locally. The local fast Ollama model can make up to four cards at a time from free-form notes. Review the generated questions and answers before saving.

Review a due flashcard, reveal the answer, and rate your recall. **Again** returns it the next day. **Hard**, **Good**, and **Easy** increase the spacing based on its current interval. Due dates follow the server's configured timezone. **Practice quiz** builds multiple-choice questions from saved cards with different answers. Imported `assignment` records can appear alongside the plan with their source and age. [Timezone settings](PLANNING.md#today-and-scheduled-alerts)

## Data, permissions, and verification

Skills, evidence, lab plans, and study progress live in the local SQLite database. Imported notes, documents, and coursework come through the DataBroker and show their provenance. Opening a source is READ. Saving evidence, project edits, draft versions, and card reviews is DRAFT. Jarvis logs operation metadata. [Security](../SECURITY.md)

```sh
uv run --no-sync python -m scripts.demo_development
```

The local run creates a study plan and project from sample text. The mock Muse run imports a recovery lab, reference notes, and an assignment through the same API used by an enrolled source.
