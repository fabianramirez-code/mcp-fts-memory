# ftsmem — memoria local MCP con SQLite FTS5

Memoria local para agentes mediante SQLite FTS5 y un servidor MCP por stdio. Diseñado para entornos corporativos que restringen instalaciones externas: solo requiere la biblioteca estándar de Python, sin dependencias, servicios externos ni sincronización.

## Requisitos

Python 3.9+ con SQLite FTS5. Compruébelo desde la raíz del repositorio:

```sh
python -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('CREATE VIRTUAL TABLE t USING fts5(x)'); print('FTS5 disponible')"
```

## Inicio rápido

Desde la raíz del repositorio (sin instalar paquetes):

```sh
python -m ftsmem save "Decisión de arquitectura" "Usar SQLite local" --type decision --topic-key architecture/sqlite
python -m ftsmem search SQLite
python -m ftsmem context
python -m ftsmem mcp
```

`mcp` mantiene el servidor stdio abierto hasta cerrar la entrada; su salida estándar se reserva para JSON-RPC. El comando global `--db RUTA` selecciona otra base y `--json` produce JSON legible por máquinas (antes del subcomando). `--help` muestra todas las opciones. Los errores se imprimen en stderr con código 1; los errores de uso de argparse tienen código 2.

## Comandos CLI

Ejemplos ejecutables desde el repositorio; los identificadores `1` presuponen una base nueva:

| Comando | Ejemplo | Función |
| --- | --- | --- |
| `mcp` | `python -m ftsmem mcp` | Servidor MCP por stdio. |
| `save` | `python -m ftsmem save "Título" "Contenido" --type decision --scope project --project demo --topic-key decision/tema` | Guarda o actualiza una clave de tema existente. |
| `search` | `python -m ftsmem search Contenido --project demo --type decision --scope project --limit 10 --all-projects` | Busca con FTS5; omita `--all-projects` para limitar al proyecto actual o a `--project`. |
| `get` | `python -m ftsmem get 1` | Recupera una observación completa. |
| `context` | `python -m ftsmem context --project demo --limit 10` | Observaciones recientes y sesiones, primero las fijadas. |
| `timeline` | `python -m ftsmem timeline 1 --before 5 --after 5` | Historial alrededor de una observación. |
| `delete` | `python -m ftsmem delete 1` | Borrado lógico; `--hard` elimina permanentemente. |
| `pin` | `python -m ftsmem pin 1` | Da prioridad en el contexto. |
| `unpin` | `python -m ftsmem unpin 1` | Quita la prioridad. |
| `stats` | `python -m ftsmem stats` | Recuentos de observaciones, sesiones y prompts. |
| `projects` | `python -m ftsmem projects` | Proyectos almacenados. |
| `export` | `python -m ftsmem export backup.json` | Exporta JSON UTF-8; sin archivo escribe en stdout. |
| `import` | `python -m ftsmem import backup.json` | Importa un respaldo JSON. |
| `setup` | `python -m ftsmem setup claude-code` | Imprime configuración lista para copiar; `setup --list` enumera los siete harnesses. |
| `version` | `python -m ftsmem version` | Imprime la versión (0.1.0). |

Ejemplo de salida estructurada: `python -m ftsmem --json search Contenido`. El proyecto predeterminado se detecta desde Git o desde el directorio actual; `FTSMEM_PROJECT` permite establecerlo explícitamente.

## Herramientas MCP

Todas usan el prefijo `fts_` y se anuncian mediante `tools/list`:

| Herramienta | Función |
| --- | --- |
| `fts_save` | Guarda o actualiza un tema por clave. |
| `fts_update` | Modifica una observación por ID. |
| `fts_delete` | Borra lógicamente o de forma permanente. |
| `fts_get` | Devuelve la observación completa. |
| `fts_search` | Busca observaciones con filtros. |
| `fts_context` | Recupera contexto reciente. |
| `fts_timeline` | Lista observaciones alrededor de un ID. |
| `fts_pin` | Fija una observación. |
| `fts_unpin` | Desfija una observación. |
| `fts_session_start` | Abre una sesión. |
| `fts_session_end` | Cierra una sesión. |
| `fts_session_summary` | Guarda un resumen de sesión. |
| `fts_save_prompt` | Guarda un prompt original. |
| `fts_search_prompts` | Busca prompts guardados. |
| `fts_suggest_topic_key` | Sugiere una clave familia/slug. |
| `fts_stats` | Devuelve los recuentos. |
| `fts_list_projects` | Enumera proyectos. |
| `fts_current_project` | Detecta el proyecto actual. |
| `fts_export` | Exporta el almacén completo. |

## Conectar un harness

Ejecute `python -m ftsmem setup --list` y `python -m ftsmem setup HARNESS` para obtener una configuración con la **ruta absoluta del Python actual**, `-m ftsmem mcp`, nombre `fts-memory`, `PYTHONPATH` apuntando al repositorio para una instalación sin paquetes. Mantenga las rutas de su propio equipo, no copie rutas de otro equipo. El proyecto se detecta desde el directorio de trabajo del harness (nombre de la raíz Git); puede forzarlo con `FTSMEM_PROJECT` en el entorno del servidor.

- **Claude Code:** `claude mcp add --scope user -e PYTHONPATH=<repo> fts-memory -- <python> -m ftsmem mcp` (sustituya `<repo>` y `<python>` por las rutas absolutas). Copie el resultado de `python -m ftsmem setup claude-code` para obtener ambas rutas automáticamente; no cambie el directorio de trabajo del harness.
- **OpenCode:** copie `python -m ftsmem setup opencode` al archivo `opencode.json`; el objeto `mcp` contiene la entrada local `fts-memory` y su entorno `PYTHONPATH`.
- **Codex:** copie `python -m ftsmem setup codex` en `~/.codex/config.toml` (tablas `mcp_servers."fts-memory"` y `env`).
- **Gemini CLI:** copie el objeto `mcpServers` de `python -m ftsmem setup gemini` en `settings.json`.
- **VS Code/Copilot:** copie el objeto `servers` de `python -m ftsmem setup vscode` en `.vscode/mcp.json`.
- **Cursor:** copie el objeto `mcpServers` de `python -m ftsmem setup cursor` en `.cursor/mcp.json`.
- **Pi:** `python -m ftsmem setup pi` imprime una definición genérica de estilo `mcpServers` para una extensión adaptadora MCP de Pi; incorpórela según las instrucciones de esa extensión (no al archivo de configuración del agente base).

## Protocolo recomendado para instrucciones del agente

Pegue lo siguiente en `AGENTS.md` o `CLAUDE.md`:

> Antes de guardar memoria, consulte `fts_search` y `fts_get` para evitar duplicados. Guarde decisiones, soluciones y descubrimientos duraderos con `fts_save`, usando `topic_key` estable para actualizar el mismo tema. Consulte `fts_context` al comenzar y use `fts_session_summary` al cerrar una sesión iniciada con `fts_session_start`. No guarde contraseñas, secretos ni datos personales.

## Datos y límites

La base predeterminada está en `~/.ftsmem/ftsmem.db`; `FTSMEM_DATA_DIR` cambia el directorio, `--db` la ruta de la base. Para respaldo portable: `python -m ftsmem export backup.json`; para restaurar: `python -m ftsmem import backup.json`. Cierre los procesos que escriben antes de copiar el archivo SQLite directamente (SQLite puede usar archivos WAL).

Todos los nombres están delimitados para permitir la coexistencia con otros servidores de memoria: herramientas `fts_*`, servidor `fts-memory`, datos en `~/.ftsmem` y variables `FTSMEM_*`. Esta versión no incluye TUI, nube, sincronización, integración Obsidian ni API HTTP.

Pruebas: `python -m unittest discover -s tests -v`.
