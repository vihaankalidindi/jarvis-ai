# Phase 1 agent and terminal

Jarvis streams a reply from local Ollama. It can read a tool result, use what it learned to choose another tool, and answer after the last step. The terminal and existing native clients use the same chat and approval endpoints.

## Start on a Mac

From the repo root, install `uv` and `age` if needed. Start Ollama with its cloud features disabled. If a local Ollama instance is already running with this setting, use that instance.

```sh
brew install uv age
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 ollama serve
```

In a second terminal from the repo root, install the locked dependencies, download the two free local models, and start Jarvis.

```sh
uv sync --locked --extra memory
ollama pull qwen3:8b
ollama pull nomic-embed-text
JARVIS_CONFIG=config/jarvis.example.toml JARVIS_MEMORY=1 uv run --no-sync python -m server
```

The example settings use local models. For stronger planning on the M4 Pro, install `gpt-oss:20b` and use `--intent reasoning`. A missing planning model falls back to the configured fast model before any tool runs. A desktop uses its fast model for planning by default. See the [model settings](ASSUMPTIONS.md#configuration).

## Try the agent

In a third terminal from the repo root, seed a local note and ask Jarvis to act on what it reads.

```sh
uv run --no-sync python -m clients.terminal 'Save a local note titled Workshop with the body Prepare the soldering kit before packing.'
uv run --no-sync python -m clients.terminal 'Read my local notes and save a new local note with the next step from Workshop.'
uv run --no-sync python -m clients.terminal 'Start a timer named Workshop for 90 seconds.'
uv run --no-sync python -m clients.terminal --audit
```

READ tools access existing data. DRAFT tools can save a requested local note. ACT tools wait for explicit approval, including timers that schedule notifications. Jarvis shows the proposed action and its exact inputs before it runs. Copy the ID from the proposal and use one of these commands.

```sh
uv run --no-sync python -m clients.terminal --approve APPROVAL_ID
uv run --no-sync python -m clients.terminal --deny APPROVAL_ID
```

The approval applies to one action and expires after five minutes. A turn pauses at its first approval. After deciding, ask Jarvis to continue if there are further steps. To review earlier audit entries, pass `--audit --audit-before ID` using the oldest entry ID shown in your current page.

## Manage memory

Memory can hold profile entries, goals, project records, notes, short documents, facts, preferences, and summaries. Search uses local embeddings. A project name narrows the search and the memory used for a terminal reply.

```sh
uv run --no-sync python -m clients.memory add goal 'Prepare the soldering kit first.' --project Workshop
uv run --no-sync python -m clients.memory list --project Workshop
uv run --no-sync python -m clients.memory search 'What do I need to prepare?' --project Workshop
uv run --no-sync python -m clients.terminal --project Workshop 'What should I do next?'
```

Use the ID printed by `list` in the edit and delete commands. Both changes require the same explicit approval as an automation. An edit replaces the record's kind, text, and project. Include the project when you want to keep that association.

```sh
uv run --no-sync python -m clients.memory edit RECORD_ID goal 'Check the soldering kit.' --project Workshop
uv run --no-sync python -m clients.memory delete RECORD_ID
```

Use `add document --file PATH` to save a UTF-8 text file of up to 4,000 characters. Use `list --before ID` to page through older records. Use `summarize` to save a local summary of recent conversation history. Refer to [limits](LIMITS.md) for the scope of the memory index and the agent loop.
