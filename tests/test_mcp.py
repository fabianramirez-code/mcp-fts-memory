"""Stdio MCP protocol integration tests."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


TOOLS = ('save update delete get search context timeline pin unpin session_start '
         'session_end session_summary save_prompt search_prompts suggest_topic_key '
         'stats list_projects current_project export').split()


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        env = dict(os.environ, FTSMEM_DATA_DIR=self.temp.name, FTSMEM_PROJECT='testproj')
        self.proc = subprocess.Popen([sys.executable, '-m', 'ftsmem.mcp_server'],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=env)
        self.counter = 0

    def tearDown(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=5)
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr.read().decode('utf-8'))
        self.proc.stdout.close()
        self.proc.stderr.close()
        self.temp.cleanup()

    def send(self, method, params=None, notification=False):
        self.counter += 1
        request = {'jsonrpc': '2.0', 'method': method}
        if not notification:
            request['id'] = self.counter
        if params is not None:
            request['params'] = params
        self.proc.stdin.write((json.dumps(request, ensure_ascii=False) + '\n').encode('utf-8'))
        self.proc.stdin.flush()
        if notification:
            return None
        result = json.loads(self.proc.stdout.readline().decode('utf-8'))
        self.assertEqual(result['id'], self.counter)
        return result

    def call(self, name, **arguments):
        response = self.send('tools/call', {'name': 'fts_' + name, 'arguments': arguments})
        self.assertNotIn('error', response)
        return json.loads(response['result']['content'][0]['text']), response['result']

    def test_handshake_and_all_tools(self):
        response = self.send('initialize', {'protocolVersion': '2025-03-26'})['result']
        self.assertEqual(response['protocolVersion'], '2025-03-26')
        self.assertEqual(response['serverInfo']['name'], 'fts-memory')
        self.assertTrue(response['instructions'])
        self.assertEqual(response['capabilities'], {'tools': {}})
        self.send('notifications/initialized', notification=True)
        tools = self.send('tools/list')['result']['tools']
        self.assertEqual({t['name'] for t in tools}, {'fts_' + t for t in TOOLS})
        for tool in tools:
            self.assertIn('inputSchema', tool)
            self.assertIn('description', tool)
            self.assertIn('readOnlyHint', tool['annotations'])
        self.assertEqual(self.send('ping')['result'], {})

    def test_roundtrip_upsert_and_error_unchanged(self):
        saved, _ = self.call('save', title='decisión ñandú', content='información ñandú',
                             topic_key='decision/bird')
        found, _ = self.call('search', query='ñandú')
        self.assertEqual(found[0]['id'], saved['id'])
        fetched, _ = self.call('get', id=saved['id'])
        self.assertEqual(fetched['content'], 'información ñandú')
        updated, _ = self.call('save', title='decisión ñandú', content='nuevo ñandú',
                               topic_key='decision/bird')
        self.assertEqual(updated['id'], saved['id'])
        self.assertEqual(updated['revision_count'], 1)
        before, _ = self.call('stats')
        response = self.send('tools/call', {'name': 'fts_save', 'arguments':
                             {'title': 'bad', 'content': 'bad', 'scope': 'invalid'}})
        self.assertTrue(response['result']['isError'])
        self.assertIn('invalid scope', response['result']['content'][0]['text'])
        after, _ = self.call('stats')
        self.assertEqual(after, before)
        self.assertEqual(self.call('get', id=saved['id'])[0]['content'], 'nuevo ñandú')

    def test_remaining_tools_and_project_filter(self):
        from ftsmem import mcp_server
        from ftsmem.store import Store
        store = Store(os.path.join(self.temp.name, 'unit.db'))
        project_override = patch.dict(os.environ, {'FTSMEM_PROJECT': 'testproj'})
        project_override.start()
        try:
            call = lambda name, **args: mcp_server.call_tool(store, 'fts_' + name, args)
            self.assertEqual(call('current_project'), 'testproj')
            self.assertEqual(call('suggest_topic_key', type='architecture', title='Auth Model'),
                             'architecture/auth-model')
            sid = call('session_start')
            self.assertTrue(call('session_end', session_id=sid))
            summary = call('session_summary', session_id=sid, title='Wrap up', content='Done')
            self.assertEqual(summary['type'], 'session_summary')
            prompt = call('save_prompt', content='Original request', session_id=sid)
            self.assertEqual(call('search_prompts', query='Original')[0]['id'], prompt['id'])
            self.assertTrue(call('pin', id=summary['id']))
            self.assertEqual(call('context')['observations'][0]['pinned'], 1)
            self.assertTrue(call('unpin', id=summary['id']))
            self.assertEqual(call('timeline', observation_id=summary['id'])[0]['id'], summary['id'])
            self.assertEqual(call('list_projects'), ['testproj'])
            self.assertEqual(len(call('export')['sessions']), 1)
            foreign = call('save', title='other', content='foreign marker', project='elsewhere')
            self.assertEqual(call('search', query='foreign'), [])
            self.assertEqual(call('search', query='foreign', all_projects=True)[0]['id'], foreign['id'])
            self.assertEqual(call('context', all_projects=True)['observations'][0]['id'], foreign['id'])
            changed = call('update', id=foreign['id'], content='revised marker')
            self.assertEqual(changed['revision_count'], 1)
            self.assertTrue(call('delete', id=foreign['id']))
            self.assertEqual(call('search', query='revised', all_projects=True), [])
        finally:
            store.close()
            project_override.stop()

    def test_protocol_errors_and_recovery(self):
        self.assertEqual(self.send('not-a-method')['error']['code'], -32601)
        self.assertEqual(self.send('tools/call', {'name': 'missing'})['error']['code'], -32602)
        self.assertEqual(self.send('tools/call', [])['error']['code'], -32602)
        self.proc.stdin.write(b'{broken\n')
        self.proc.stdin.flush()
        malformed = json.loads(self.proc.stdout.readline().decode('utf-8'))
        self.assertEqual((malformed['error']['code'], malformed['id']), (-32700, None))
        self.send('notifications/anything', notification=True)
        self.assertEqual(self.send('ping')['result'], {})


if __name__ == '__main__':
    unittest.main()
