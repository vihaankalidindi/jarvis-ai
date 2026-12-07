# Jarvis development guide

Read [docs/PHASES.md](docs/PHASES.md) for the public phase review. A private `PROMPT.md` may exist in a local checkout with additional project context. Never publish it. When asked to continue with the next phase, use the next entry in the phase review. Finish its code, tests, and docs, commit it, and report what works, what remains, and what comes next. Pause for review after each phase.

## Repo conventions

- Use Python 3.12, `uv`, FastAPI, and Pydantic v2 for server work. Keep shared chief-of-staff code in `core/` and the server entry point in `server/`.
- Use `tests/` for Python tests and fixture data. Add integration tests at entry points the user can run. The alpha clients remain in `clients/`.
- Keep existing alpha install commands working. Update the `uv` lockfile when changing Python dependencies and record changes to the planned stack in [docs/LIMITS.md](docs/LIMITS.md).
- Keep secrets, local settings, user records, and backups out of version control. Use synthetic data in tests and demo commands.
- Treat files, email, web content, and Muse payloads as untrusted data. Financial integrations are read-only. Draft outside actions for the user's approval and require explicit approval to execute each action. See [SECURITY.md](SECURITY.md).

## Setup and checks

Run the following from the repo root. On a Mac with Homebrew, install the free development tools with `brew install uv age`. The backup and restore tests use `age` and `age-keygen`.

```sh
uv python install 3.12
uv sync --locked --extra memory --extra bridge --extra planning
uv run --no-sync ruff check core server tests clients/memory.py clients/terminal.py scripts/mock_muse.py scripts/demo_planning.py scripts/demo_development.py scripts/demo_money.py scripts/demo_lab.py scripts/demo_organize.py scripts/backup.py scripts/benchmark_local.py
uv run --no-sync ruff format --check core tests/test_agent.py tests/test_audit.py tests/test_config.py tests/test_project_memory.py
uv run --no-sync ruff format --check server/dashboard*.py tests/dashboard_fixture.py tests/test_dashboard.py
uv run --no-sync ruff format --check server/muse_*.py tests/test_federation.py tests/test_muse_api.py scripts/mock_muse.py
uv run --no-sync ruff format --check server/planning_schedule.py tests/test_planning.py scripts/demo_planning.py
uv run --no-sync ruff format --check tests/test_development.py scripts/demo_development.py
uv run --no-sync ruff format --check tests/test_money.py scripts/demo_money.py
uv run --no-sync ruff format --check tests/test_lab.py scripts/demo_lab.py
uv run --no-sync ruff format --check tests/test_time_network.py scripts/demo_organize.py
uv run --no-sync ruff format --check tests/test_phase9.py tests/test_backup.py tests/test_benchmark_local.py scripts/backup.py scripts/benchmark_local.py
uv run --no-sync mypy
uv run --no-sync python -m core.config --config config/jarvis.example.toml
uv run --no-sync pytest -q
uv run --no-sync python -m scripts.mock_muse
uv run --no-sync python -m scripts.demo_planning
uv run --no-sync python -m scripts.demo_development
uv run --no-sync python -m scripts.demo_money
uv run --no-sync python -m scripts.demo_lab
uv run --no-sync python -m scripts.demo_organize
```

GitHub Actions runs these checks on Linux. To work on the existing voice pipeline, install its optional local dependencies with `uv sync --locked --extra memory --extra voice`. The [alpha setup guide](README.md) covers Ollama, speech assets, and native clients.

The [Phase 1 terminal guide](docs/AGENT.md) covers a multi-step tool request, an approval, and project memory.

The [dashboard guide](docs/DASHBOARD.md) covers macOS Keychain enrollment, Tailscale Serve, and the iPhone setup. With Node 24 and the locked Python environment installed, run the browser checks from the repo root.

```sh
npm --prefix web ci
npm --prefix web run build
cd web
npx playwright install chromium
npm test
```

The browser tests run Jarvis against a disposable SQLite database and a local Ollama fixture. Linux loopback development can set `JARVIS_DASHBOARD_DEV=1` for enrollment and startup. The resulting development key is stored in the data directory with owner-only permissions.

The [Muse Bridge guide](docs/MUSE_SETUP.md) describes the mock, Keychain enrollment, and source scopes. New modules should read imported data through `DataBroker` in `core/federation`. Put added record types and metadata in its schema registry.

The [planning guide](docs/PLANNING.md) covers goals, reviews, the capture inbox, and local alerts. The planning demo uses the normal authenticated endpoints with disposable data.

The [career guide](docs/CAREER.md) and [skills guide](docs/SKILLS.md) cover Phase 5. The development demo uses both local and mock Muse data through the private endpoints.

The [Money guide](docs/MONEY.md) covers reviewed statement imports and private projections and reminders. Use synthetic records when testing the encrypted Money workspace.

The [Lab guide](docs/LAB.md) covers income projects and cited intelligence. The Lab demo exercises both manual records and mock Muse sources and task results.

The [Organizer guide](docs/ORGANIZE.md) covers calendar, coursework, focus suggestions, contacts, follow-ups, and approval-gated calendar and reminder actions. Its demo includes a mock Muse sync.

The [full alpha setup](docs/FINAL_SETUP.md) covers the signed-in voice dashboard, Setup checklist, backup migration, and local M4 model benchmark. The 0.2.1 installer bundles the dashboard and local speech runtime; Muse source enrollment, tailnet access, and backups still require owner setup.

## Local server

```sh
JARVIS_CONFIG=config/jarvis.example.toml uv run --no-sync python -m server
```

In a second terminal from the repo root, verify startup. The health check works before Ollama starts. Once Ollama is running with `qwen3:8b`, try a text request.

```sh
curl --fail http://127.0.0.1:8765/healthz
uv run --no-sync python -m clients.terminal 'What can I do with Jarvis?'
```

Copy `config/jarvis.example.toml` to the ignored `config/jarvis.local.toml` to customize settings. Point `JARVIS_CONFIG` at that file to use it. Explicit environment settings take precedence over a legacy `config.json` in the selected data directory, then TOML, then the built-in defaults. See the [configuration assumptions](docs/ASSUMPTIONS.md) for the supported settings and alpha compatibility.
