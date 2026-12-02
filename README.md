# ftsmem — local MCP memory with SQLite FTS5

Local memory for agents built on SQLite FTS5 and an MCP server over stdio. Designed for corporate environments that restrict external installations: it only requires the Python standard library, with no dependencies, external services, or synchronization.

## Requirements

Python 3.9+ with SQLite FTS5. Check it from the repository root:

```sh
python -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('CREATE VIRTUAL TABLE t USING fts5(x)'); print('FTS5 available')"
```

## Quick start

From the repository root (no packages to install):

```sh
python -m ftsmem save "Architecture decision" "Use local SQLite" --type decision --topic-key architecture/sqlite
python -m ftsmem search SQLite
python -m ftsmem context
python -m ftsmem mcp
```

`mcp` keeps the stdio server open until its input is closed; its standard output is reserved for JSON-RPC. The global option `--db PATH` selects a different database and `--json` produces machine-readable JSON (both go before the subcommand). `--help` shows every option. Errors are printed to stderr with exit code 1; argparse usage errors exit with code 2.

## CLI commands

Examples you can run from the repository; the `1` identifiers assume a fresh database:

| Command | Example | Purpose |
| --- | --- | --- |
| `mcp` | `python -m ftsmem mcp` | MCP server over stdio. |
| `save` | `python -m ftsmem save "Title" "Content" --type decision --scope project --project demo --topic-key decision/topic` | Saves an observation, or updates an existing topic key. |
| `search` | `python -m ftsmem search Content --project demo --type decision --scope project --limit 10 --all-projects` | Searches with FTS5; omit `--all-projects` to limit results to the current project or to `--project`. |
| `get` | `python -m ftsmem get 1` | Retrieves a full observation. |
| `context` | `python -m ftsmem context --project demo --limit 10` | Recent observations and sessions, pinned ones first. |
| `timeline` | `python -m ftsmem timeline 1 --before 5 --after 5` | History around an observation. |
| `delete` | `python -m ftsmem delete 1` | Soft delete; `--hard` removes it permanently. |
| `pin` | `python -m ftsmem pin 1` | Gives it priority in the context. |
| `unpin` | `python -m ftsmem unpin 1` | Removes the priority. |
| `stats` | `python -m ftsmem stats` | Counts of observations, sessions, and prompts. |
| `projects` | `python -m ftsmem projects` | Stored projects. |
| `export` | `python -m ftsmem export backup.json` | Exports UTF-8 JSON; without a file it writes to stdout. |
| `import` | `python -m ftsmem import backup.json` | Imports a JSON backup. |
| `setup` | `python -m ftsmem setup claude-code` | Prints ready-to-copy configuration; `setup --list` lists the seven harnesses. |
| `version` | `python -m ftsmem version` | Prints the version (0.1.0). |

Structured output example: `python -m ftsmem --json search Content`. The default project is detected from Git or from the current directory; `FTSMEM_PROJECT` lets you set it explicitly.

## MCP tools

All of them use the `fts_` prefix and are advertised through `tools/list`:

| Tool | Purpose |
| --- | --- |
| `fts_save` | Saves or updates a topic by key. |
| `fts_update` | Modifies an observation by ID. |
| `fts_delete` | Deletes softly or permanently. |
| `fts_get` | Returns the full observation. |
| `fts_search` | Searches observations with filters. |
| `fts_context` | Retrieves recent context. |
| `fts_timeline` | Lists observations around an ID. |
| `fts_pin` | Pins an observation. |
| `fts_unpin` | Unpins an observation. |
| `fts_session_start` | Opens a session. |
| `fts_session_end` | Closes a session. |
| `fts_session_summary` | Saves a session summary. |
| `fts_save_prompt` | Saves an original prompt. |
| `fts_search_prompts` | Searches saved prompts. |
| `fts_suggest_topic_key` | Suggests a family/slug key. |
| `fts_stats` | Returns the counts. |
| `fts_list_projects` | Lists projects. |
| `fts_current_project` | Detects the current project. |
| `fts_export` | Exports the entire store. |

## Connecting a harness

Run `python -m ftsmem setup --list` and `python -m ftsmem setup HARNESS` to get a configuration with the **absolute path of the current Python**, `-m ftsmem mcp`, the name `fts-memory`, and `PYTHONPATH` pointing at the repository for a package-free installation. Keep the paths from your own machine; do not copy paths from another machine. The project is detected from the harness's working directory (the name of the Git root); you can force it with `FTSMEM_PROJECT` in the server's environment.

- **Claude Code:** `claude mcp add --scope user -e PYTHONPATH=<repo> fts-memory -- <python> -m ftsmem mcp` (replace `<repo>` and `<python>` with the absolute paths). Copy the output of `python -m ftsmem setup claude-code` to get both paths automatically; do not change the harness's working directory.
- **OpenCode:** copy `python -m ftsmem setup opencode` into the `opencode.json` file; the `mcp` object contains the local `fts-memory` entry and its `PYTHONPATH` environment.
- **Codex:** copy `python -m ftsmem setup codex` into `~/.codex/config.toml` (tables `mcp_servers."fts-memory"` and `env`).
- **Gemini CLI:** copy the `mcpServers` object from `python -m ftsmem setup gemini` into `settings.json`.
- **VS Code/Copilot:** copy the `servers` object from `python -m ftsmem setup vscode` into `.vscode/mcp.json`.
- **Cursor:** copy the `mcpServers` object from `python -m ftsmem setup cursor` into `.cursor/mcp.json`.
- **Pi:** `python -m ftsmem setup pi` prints a generic `mcpServers`-style definition for a Pi MCP adapter extension; add it following that extension's instructions (not to the base agent's configuration file).

## Recommended protocol for agent instructions

Paste the following into `AGENTS.md` or `CLAUDE.md`:

> Before saving memory, check `fts_search` and `fts_get` to avoid duplicates. Save lasting decisions, solutions, and discoveries with `fts_save`, using a stable `topic_key` to update the same topic. Check `fts_context` when you start, and use `fts_session_summary` when closing a session started with `fts_session_start`. Do not save passwords, secrets, or personal data.

## Data and limits

The default database lives at `~/.ftsmem/ftsmem.db`; `FTSMEM_DATA_DIR` changes the directory and `--db` the database path. For a portable backup: `python -m ftsmem export backup.json`; to restore: `python -m ftsmem import backup.json`. Close any writing processes before copying the SQLite file directly (SQLite may use WAL files).

All names are namespaced so it can coexist with other memory servers: `fts_*` tools, the `fts-memory` server, data in `~/.ftsmem`, and `FTSMEM_*` variables. This version does not include a TUI, cloud, synchronization, Obsidian integration, or an HTTP API.

Tests: `python -m unittest discover -s tests -v`.
