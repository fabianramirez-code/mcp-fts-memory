"""Command-line interface for the local memory store."""
import argparse
import json
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys

from ftsmem import __version__
from ftsmem.store import Store

HARNESSES = ('claude-code', 'opencode', 'codex', 'gemini', 'vscode', 'cursor', 'pi')
ROOT = str(Path(__file__).resolve().parents[1])


def setup(harness):
    python = sys.executable
    args = ['-m', 'ftsmem', 'mcp']
    environment = {'PYTHONPATH': ROOT}
    if harness == 'claude-code':
        quote = subprocess.list2cmdline if sys.platform == 'win32' else shlex.join
        return ('claude mcp add --scope user -e PYTHONPATH=' + quote([ROOT]) +
                ' fts-memory -- ' + quote([python, *args]))
    if harness == 'codex':
        return ('# ~/.codex/config.toml\n[mcp_servers."fts-memory"]\ncommand = ' + json.dumps(python) +
                '\nargs = ' + json.dumps(args) +
                '\n[mcp_servers."fts-memory".env]\nPYTHONPATH = ' + json.dumps(ROOT))
    if harness == 'pi':
        return json.dumps({'mcpServers': {'fts-memory': {'command': python, 'args': args,
                            'env': environment}}}, ensure_ascii=False, indent=2)
    if harness == 'opencode':
        value = {'mcp': {'fts-memory': {'type': 'local', 'command': [python, *args],
                                       'environment': environment, 'enabled': True}}}
        return json.dumps(value, indent=2)
    value = {'command': python, 'args': args, 'env': environment}
    if harness == 'gemini':
        value = {'mcpServers': {'fts-memory': value}}
    elif harness == 'vscode':
        value = {'servers': {'fts-memory': {'type': 'stdio', **value}}}
    else:
        value = {'mcpServers': {'fts-memory': value}}
    return json.dumps(value, indent=2)


def parser():
    p = argparse.ArgumentParser(prog='ftsmem')
    p.add_argument('--db', help='SQLite database path (default: FTSMEM_DATA_DIR/ftsmem.db)')
    p.add_argument('--json', action='store_true', help='print machine-readable JSON')
    commands = p.add_subparsers(dest='command', required=True)
    commands.add_parser('mcp', help='serve MCP over stdio')
    save = commands.add_parser('save', help='save an observation')
    save.add_argument('title')
    save.add_argument('content')
    for option in ('type', 'scope', 'project', 'topic-key'):
        save.add_argument('--' + option)
    search = commands.add_parser('search', help='search observations')
    search.add_argument('query')
    for option in ('project', 'type', 'scope'):
        search.add_argument('--' + option)
    search.add_argument('--limit', type=int, default=20)
    search.add_argument('--all-projects', action='store_true')
    for command in ('get', 'delete', 'pin', 'unpin', 'timeline'):
        sub = commands.add_parser(command)
        sub.add_argument('id', type=int)
        if command == 'delete':
            sub.add_argument('--hard', action='store_true')
        if command == 'timeline':
            sub.add_argument('--before', type=int, default=5)
            sub.add_argument('--after', type=int, default=5)
    context = commands.add_parser('context')
    context.add_argument('--project')
    context.add_argument('--limit', type=int, default=20)
    for command in ('stats', 'projects', 'version'):
        commands.add_parser(command)
    export = commands.add_parser('export')
    export.add_argument('file', nargs='?')
    imported = commands.add_parser('import')
    imported.add_argument('file')
    config = commands.add_parser('setup')
    config.add_argument('harness', nargs='?', choices=HARNESSES)
    config.add_argument('--list', action='store_true', help='list supported harnesses')
    return p


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    args = parser().parse_args(argv)
    try:
        if args.command == 'setup':
            if not args.list and args.harness is None:
                raise ValueError('specify a harness or --list')
            value = list(HARNESSES) if args.list else setup(args.harness)
        elif args.command == 'version':
            value = __version__
        else:
            with_store = Store(args.db)
            try:
                store = with_store
                command = args.command
                if command == 'mcp':
                    from ftsmem.mcp_server import serve
                    serve(store=store)
                    return 0
                if command == 'save':
                    value = store.save_observation(args.title, args.content,
                        type=args.type or 'memory', scope=args.scope or 'project',
                        project=args.project if args.project is not None else store.detect_project(),
                        topic_key=args.topic_key)
                elif command == 'search':
                    project = None if args.all_projects else (args.project if args.project is not None else store.detect_project())
                    value = store.search(args.query, project=project, type=args.type,
                                         scope=args.scope, limit=args.limit)
                elif command == 'get':
                    value = store.get_observation(args.id)
                    if value is None:
                        raise ValueError('observation not found')
                elif command == 'context':
                    value = store.context(project=args.project if args.project is not None else store.detect_project(), limit=args.limit)
                elif command == 'timeline':
                    value = store.timeline(args.id, args.before, args.after)
                elif command == 'delete':
                    value = store.delete_observation(args.id, hard=args.hard)
                elif command == 'pin':
                    value = store.pin_observation(args.id)
                elif command == 'unpin':
                    value = store.unpin_observation(args.id)
                elif command == 'stats':
                    value = store.stats()
                elif command == 'projects':
                    value = store.list_projects()
                elif command == 'export':
                    value = store.export_all()
                    if args.file:
                        Path(args.file).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                        value = 'Exported to ' + args.file
                elif command == 'import':
                    store.import_all(json.loads(Path(args.file).read_text(encoding='utf-8')))
                    value = 'Imported ' + args.file
            finally:
                with_store.close()
        if args.json or args.command == 'export' and not args.file:
            print(json.dumps(value, ensure_ascii=False, indent=2))
        elif isinstance(value, str):
            print(value)
        else:
            print(json.dumps(value, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print('ftsmem: ' + str(exc), file=sys.stderr)
        return 1
