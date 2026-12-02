"""Zero-dependency, newline-delimited JSON-RPC MCP stdio server."""
import io
import json
import sys

from ftsmem import __version__
from ftsmem.store import Store


VERSIONS = ('2024-11-05', '2025-03-26', '2025-06-18')
INSTRUCTIONS = ('Search before saving. Use topic_key to evolve a topic via upsert; '
                'save durable decisions, bugfixes, and discoveries. Call '
                'fts_session_summary at session close.')

# name: (description, properties expressed as name: (JSON type, required), read-only, destructive)
SPECS = {
    'save': ('Save an observation; topic_key upserts within project and scope.',
             {'title': ('string', 1), 'content': ('string', 1), 'type': ('string', 0),
              'scope': ('string', 0), 'project': ('string', 0), 'topic_key': ('string', 0),
              'session_id': ('integer', 0)}, False, False),
    'update': ('Update an observation by ID.', {'id': ('integer', 1), 'title': ('string', 0),
              'content': ('string', 0), 'type': ('string', 0), 'scope': ('string', 0),
              'project': ('string', 0), 'topic_key': ('string', 0), 'session_id': ('integer', 0)}, False, False),
    'delete': ('Soft-delete an observation, or permanently delete with hard_delete.',
               {'id': ('integer', 1), 'hard_delete': ('boolean', 0)}, False, True),
    'get': ('Get a complete observation by ID.', {'id': ('integer', 1)}, True, False),
    'search': ('Search observations by keywords; default to the current project.',
               {'query': ('string', 1), 'project': ('string', 0), 'all_projects': ('boolean', 0),
                'type': ('string', 0), 'scope': ('string', 0), 'limit': ('integer', 0)}, True, False),
    'context': ('Get recent sessions and observations, pinned first.',
                {'project': ('string', 0), 'all_projects': ('boolean', 0), 'limit': ('integer', 0),
                 'max_chars': ('integer', 0)}, True, False),
    'timeline': ('Get chronological observations around an ID.',
                 {'observation_id': ('integer', 1), 'before': ('integer', 0), 'after': ('integer', 0)}, True, False),
    'pin': ('Pin an observation for context priority.', {'id': ('integer', 1)}, False, False),
    'unpin': ('Unpin an observation.', {'id': ('integer', 1)}, False, False),
    'session_start': ('Start a session in the current project.', {'project': ('string', 0)}, False, False),
    'session_end': ('End a session.', {'session_id': ('integer', 1)}, False, False),
    'session_summary': ('Save a session summary observation.',
                        {'session_id': ('integer', 1), 'title': ('string', 1),
                         'content': ('string', 1), 'scope': ('string', 0)}, False, False),
    'save_prompt': ('Save an original user prompt.',
                    {'content': ('string', 1), 'session_id': ('integer', 0),
                     'project': ('string', 0)}, False, False),
    'search_prompts': ('Search stored user prompts.',
                       {'query': ('string', 1), 'project': ('string', 0),
                        'all_projects': ('boolean', 0), 'limit': ('integer', 0)}, True, False),
    'suggest_topic_key': ('Suggest a stable family/slug topic key.',
                          {'type': ('string', 0), 'title': ('string', 0),
                           'content': ('string', 0)}, True, False),
    'stats': ('Count observations, sessions and prompts.', {}, True, False),
    'list_projects': ('List projects with stored records.', {}, True, False),
    'current_project': ('Detect the current project.', {}, True, False),
    'export': ('Export the complete store as JSON.', {}, True, False),
}


def tools_list():
    """Return advertised tool schemas and MCP annotations."""
    result = []
    for name, (description, fields, readonly, destructive) in SPECS.items():
        result.append({'name': 'fts_' + name, 'description': description,
                       'inputSchema': {'type': 'object',
                                       'properties': {key: {'type': kind} for key, (kind, _) in fields.items()},
                                       'required': [key for key, (_, required) in fields.items() if required],
                                       'additionalProperties': False},
                       'annotations': {'readOnlyHint': readonly, 'destructiveHint': destructive,
                                       'idempotentHint': readonly, 'openWorldHint': False}})
    return result


def _arguments(name, args):
    if not isinstance(name, str) or not name.startswith('fts_') or name[4:] not in SPECS:
        raise ValueError('unknown tool')
    fields = SPECS[name[4:]][1]
    if not isinstance(args, dict) or set(args) - set(fields):
        raise ValueError('invalid tool arguments')
    for key, (kind, required) in fields.items():
        if required and key not in args:
            raise ValueError('missing required argument: ' + key)
        if key in args:
            value = args[key]
            valid = ((kind == 'string' and isinstance(value, str)) or
                     (kind == 'boolean' and isinstance(value, bool)) or
                     (kind == 'integer' and type(value) is int))
            if not valid:
                raise ValueError('invalid argument type: ' + key)
    return name[4:], args


def call_tool(store, name, args):
    """Call an advertised store operation; argument shape is checked before writes."""
    name, a = _arguments(name, args)
    project = lambda: a.get('project', store.detect_project())
    search_project = lambda: None if a.get('all_projects', False) else project()
    if name == 'save':
        return store.save_observation(a['title'], a['content'], type=a.get('type', 'memory'),
                                      scope=a.get('scope', 'project'), project=project(),
                                      topic_key=a.get('topic_key'), session_id=a.get('session_id'))
    if name == 'update':
        return store.update_observation(a['id'], **{k: v for k, v in a.items() if k != 'id'})
    if name == 'delete':
        return store.delete_observation(a['id'], hard=a.get('hard_delete', False))
    if name == 'get':
        return store.get_observation(a['id'])
    if name == 'search':
        return store.search(a['query'], project=search_project(), type=a.get('type'),
                            scope=a.get('scope'), limit=a.get('limit', 20))
    if name == 'context':
        return store.context(project=search_project(), limit=a.get('limit', 20),
                             max_chars=a.get('max_chars', 12000))
    if name == 'timeline':
        return store.timeline(a['observation_id'], a.get('before', 5), a.get('after', 5))
    if name == 'pin':
        return store.pin_observation(a['id'])
    if name == 'unpin':
        return store.unpin_observation(a['id'])
    if name == 'session_start':
        return store.session_start(project=project())
    if name == 'session_end':
        return store.session_end(a['session_id'])
    if name == 'session_summary':
        return store.session_summary(a['session_id'], a['title'], a['content'], a.get('scope', 'project'))
    if name == 'save_prompt':
        return store.save_prompt(a['content'], session_id=a.get('session_id'), project=project())
    if name == 'search_prompts':
        return store.search_prompts(a['query'], project=search_project(), limit=a.get('limit', 20))
    if name == 'suggest_topic_key':
        return store.suggest_topic_key(a.get('type', 'memory'), a.get('title', ''), a.get('content', ''))
    if name == 'stats':
        return store.stats()
    if name == 'list_projects':
        return store.list_projects()
    if name == 'current_project':
        return store.detect_project()
    return store.export_all()


def _error(code, message, request_id):
    return {'jsonrpc': '2.0', 'id': request_id, 'error': {'code': code, 'message': message}}


def dispatch(store, request):
    """Dispatch one decoded JSON-RPC message, returning None for notifications."""
    if not isinstance(request, dict) or request.get('jsonrpc') != '2.0' or not isinstance(request.get('method'), str):
        return _error(-32600, 'Invalid Request', None)
    if 'id' not in request:
        return None
    request_id = request['id']
    method = request['method']
    params = request.get('params', {})
    if not isinstance(params, dict):
        return _error(-32602, 'Invalid params', request_id)
    if method == 'initialize':
        version = params.get('protocolVersion')
        result = {'protocolVersion': version if version in VERSIONS else VERSIONS[-1],
                  'serverInfo': {'name': 'fts-memory', 'version': __version__},
                  'capabilities': {'tools': {}}, 'instructions': INSTRUCTIONS}
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': tools_list()}
    elif method == 'tools/call':
        name = params.get('name')
        args = params.get('arguments', {})
        try:
            tool_name, args = _arguments(name, args)
        except ValueError as exc:
            return _error(-32602, str(exc), request_id)
        try:
            value = call_tool(store, 'fts_' + tool_name, args)
            result = {'content': [{'type': 'text', 'text': json.dumps(value, indent=2, ensure_ascii=False)}]}
        except Exception as exc:
            result = {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}
    else:
        return _error(-32601, 'Method not found', request_id)
    return {'jsonrpc': '2.0', 'id': request_id, 'result': result}


def serve(store=None, stdin=None, stdout=None):
    """Serve requests until EOF. Caller-owned streams and stores remain open."""
    if stdin is None:
        stdin = sys.stdin
    if stdout is None:
        stdout = sys.stdout
    if stdin is sys.stdin and hasattr(stdin, 'buffer'):
        stdin = io.TextIOWrapper(stdin.buffer, encoding='utf-8', newline='\n')
    if stdout is sys.stdout and hasattr(stdout, 'buffer'):
        stdout = io.TextIOWrapper(stdout.buffer, encoding='utf-8', newline='\n', write_through=True)
    owned = store is None
    if owned:
        store = Store()
    try:
        for line in stdin:
            try:
                request = json.loads(line)
            except (ValueError, UnicodeError):
                response = _error(-32700, 'Parse error', None)
            else:
                response = dispatch(store, request)
            if response is not None:
                stdout.write(json.dumps(response, ensure_ascii=False) + '\n')
                stdout.flush()
    finally:
        if owned:
            store.close()


def main():
    serve()


if __name__ == '__main__':
    main()
