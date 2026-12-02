# ftsmem — Engram Lite (local MCP memory)
Lite, zero-dependency Python port of the memory core of Engram (`E:\Gentleman\engram`, Go + SQLite FTS5 + MCP).
No TUI, no cloud, no sync: one local stdio MCP server + CLI that harnesses (Claude Code, OpenCode, Codex, Gemini CLI, Pi, VS Code, Cursor) can connect to.

## Specs

- S1 — User request (verbatim): "hacer una version Lite de este proyecto: "E:\Gentleman\engram\" es decir usando las mismas tecnologias pero sin interfaz TUI, solo un MCP local capaz de conectarse a los Harness. Para que usen esta version de engram, pero en local."
- S2 — "Hay empresas que no dejan instalar nada externo por eso es que este proyecto debe de usar las tecnologias de engram, pero a lo mejor un python que levante en local". Decision (parent): Python >= 3.9 standard library ONLY (sqlite3 with FTS5, json, argparse, unittest). No pip packages, no third-party MCP SDK, no compiled binaries. Runs with `python -m ftsmem ...` from a checkout, no install step required.
- S3 — "mientras este ejecutando se pueda guardar recuperar y demas cosas que hace engram". Required capabilities, mirroring Engram's memory core (reference: `E:\Gentleman\engram\internal\store\store.go`, `E:\Gentleman\engram\internal\mcp\mcp.go`):
  - observations: save (title, content, type, scope project|personal|global, project, topic_key, session), topic_key upsert (same project+scope+topic_key updates the existing row and bumps a revision count instead of duplicating), update by id, soft delete (and optional hard delete), get full observation by id, pin/unpin.
  - full-text search with SQLite FTS5 (bm25 ranking) over title/content/type/topic_key, filters project/type/scope/limit, safe query sanitizing (user text never raises FTS5 syntax errors).
  - context: recent sessions + recent observations (pinned first) for a project, bounded output.
  - timeline: observations around a given observation id (before/after) in chronological order.
  - sessions: start, end, session summary (stored as an observation of type `session_summary`).
  - user prompts: save prompt, search prompts.
  - suggest topic_key from type/title (family/slug format like Engram, e.g. `architecture/auth-model`).
  - stats, list projects, current project detection (git repo root name, else directory name, lowercased).
  - export/import JSON of the whole store.
- S4 — "obvio usa comandos que no colisionen con engram". Naming (parent decision): CLI `ftsmem` (`python -m ftsmem`), MCP server name `fts-memory`, MCP tool prefix `fts_` (never `mem_`), data dir `~/.ftsmem/` (db `~/.ftsmem/ftsmem.db`), env vars `FTSMEM_DATA_DIR`, `FTSMEM_PROJECT`. Never read/write `~/.engram` or `ENGRAM_*`.
- S5 — MCP: JSON-RPC 2.0 over stdio, newline-delimited, protocol versions incl. `2024-11-05`/`2025-03-26`/`2025-06-18` (echo the client's if supported), `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call` (results as `content:[{type:"text",text:...}]`, `isError:true` on tool errors), proper JSON-RPC errors for unknown methods / bad params. Server `instructions` with a short memory protocol (search before save, topic_key upsert). Logs only to stderr; stdout carries only protocol messages.
- S6 — "en el readme deja las instrucciones y los comandos de uso": README.md (Spanish, user's language) with requirements, quick start, every CLI command, every MCP tool, harness configuration snippets (Claude Code, OpenCode, Codex, Gemini CLI, VS Code/Copilot, Cursor, Pi), coexistence with Engram, data location, backup/export.

## Tasks

- T1 — S2,S3,S4: `ftsmem/store.py` storage layer (schema, FTS5, all S3 operations) + `tests/test_store.py`. Route: gentle-ai-worker. Commit: 955c63f
- T2 — S3,S4,S5: `ftsmem/mcp_server.py` stdio MCP server exposing `fts_*` tools over the store + `tests/test_mcp.py` (subprocess end-to-end over stdio). Route: gentle-ai-worker. Commit: eac9287
- T3 — S2,S4,S6: `ftsmem/cli.py` + `ftsmem/__main__.py` CLI (`mcp`, `save`, `search`, `get`, `context`, `timeline`, `delete`, `stats`, `projects`, `export`, `import`, `setup <harness>` printing config snippet, `version`) + `tests/test_cli.py` + `README.md`. Route: gentle-ai-worker. Commit: 60fec56

## Log

- L1 — User (original request, verbatim): "En esta carpeta hay que hacer una version Lite de este proyecto: "E:\Gentleman\engram\" es decir usando las mismas tecnologias pero sin interfaz TUI, solo un MCP local capaz de conectarse a los Harness. Para que usen esta version de engram, pero en local. Hay empresas que no dejan instalar nada externo por eso es que este proyecto debe de usar las tecnologias de engram, pero a lo mejor un python que levante en local y mientras este ejecutando se pueda guardar recuperar y demas cosas que hace engram, en el readme deja las instrucciones y los comandos de uso, obvio usa comandos que no colisionen con engram."
- L2 — Parent: verified Python 3.12.6 sqlite3 ships FTS5 (SQLite 3.45.3). Chose stdlib-only Python to satisfy "no external installs".
- L3 — Parent: spot check found harness snippets pinned cwd to the checkout (project detection would always be "mcp-fts-memory"); fixed to PYTHONPATH-only, verified server launched from another workspace detects that project.
