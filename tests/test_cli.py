"""Public CLI subprocess checks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CLITest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name) / 'one'

    def run_cli(self, *args, data=None):
        env = dict(os.environ, FTSMEM_DATA_DIR=str(data or self.data), FTSMEM_PROJECT='cli-test')
        return subprocess.run([sys.executable, '-m', 'ftsmem', *map(str, args)], cwd=ROOT,
                              env=env, capture_output=True, text=True, encoding='utf-8')

    def test_flow_and_preserve(self):
        saved = self.run_cli('save', 'Título', 'texto único', '--topic-key', 'test/key')
        self.assertEqual((saved.returncode, saved.stderr), (0, ''))
        found = self.run_cli('search', 'único')
        self.assertEqual((found.returncode, found.stderr), (0, ''))
        self.assertIn('Título', found.stdout)
        items = self.run_cli('--json', 'search', 'único')
        self.assertEqual((items.returncode, items.stderr), (0, ''))
        oid = json.loads(items.stdout)[0]['id']
        for command in ('get', 'pin', 'unpin'):
            result = self.run_cli(command, oid)
            self.assertEqual((result.returncode, result.stderr), (0, ''))
        self.assertIn('texto único', self.run_cli('get', oid).stdout)
        deleted = self.run_cli('delete', oid)
        self.assertEqual((deleted.returncode, deleted.stderr), (0, ''))
        self.assertEqual(json.loads(self.run_cli('--json', 'stats').stdout)['observations'], 0)

    def test_invalid_scope_is_atomic(self):
        before = self.run_cli('--json', 'stats')
        bad = self.run_cli('save', 'bad', 'body', '--scope', 'invalid')
        self.assertIn(bad.returncode, (1, 2))
        self.assertTrue(bad.stderr.strip())
        self.assertEqual(json.loads(before.stdout), json.loads(self.run_cli('--json', 'stats').stdout))

    def test_export_import(self):
        self.assertEqual(self.run_cli('save', 'backup', 'restored').returncode, 0)
        exported = self.run_cli('export')
        self.assertEqual(exported.returncode, 0)
        payload = json.loads(exported.stdout)
        self.assertEqual(payload['observations'][0]['title'], 'backup')
        path = Path(self.temp.name) / 'backup.json'
        path.write_text(exported.stdout, encoding='utf-8')
        imported = self.run_cli('import', path, data=Path(self.temp.name) / 'two')
        self.assertEqual((imported.returncode, imported.stderr), (0, ''))
        self.assertIn('backup', self.run_cli('search', 'restored', data=Path(self.temp.name) / 'two').stdout)

    def test_documented_commands(self):
        self.assertEqual(self.run_cli('save', 'Título', 'Contenido', '--type', 'decision',
                                      '--scope', 'project', '--project', 'demo',
                                      '--topic-key', 'decision/tema').returncode, 0)
        for argv in (('search', 'Contenido', '--project', 'demo', '--type', 'decision',
                      '--scope', 'project', '--limit', '10', '--all-projects'),
                     ('get', '1'), ('context', '--project', 'demo', '--limit', '10'),
                     ('timeline', '1', '--before', '5', '--after', '5'), ('pin', '1'),
                     ('unpin', '1'), ('stats',), ('projects',), ('export',),
                     ('--json', 'search', 'Contenido'), ('version',), ('--help',)):
            with self.subTest(argv=argv):
                result = self.run_cli(*argv)
                self.assertEqual((result.returncode, result.stderr), (0, ''))
        for harness in ('claude-code', 'opencode', 'codex', 'gemini', 'vscode', 'cursor', 'pi'):
            with self.subTest(harness=harness):
                result = self.run_cli('setup', harness)
                self.assertEqual((result.returncode, result.stderr), (0, ''))
                self.assertIn('fts-memory', result.stdout)
        path = Path(self.temp.name) / 'backup.json'
        self.assertEqual(self.run_cli('export', path).returncode, 0)
        self.assertEqual(self.run_cli('import', path, data=Path(self.temp.name) / 'other').returncode, 0)
        self.assertEqual(self.run_cli('delete', '1', '--hard').returncode, 0)
        self.assertEqual(self.run_cli('mcp').returncode, 0)  # EOF on subprocess stdin

    def test_setup_preserves_workspace_project(self):
        for harness in ('claude-code', 'opencode', 'codex', 'gemini', 'vscode', 'cursor', 'pi'):
            with self.subTest(harness=harness):
                output = self.run_cli('setup', harness)
                self.assertEqual((output.returncode, output.stderr), (0, ''))
                self.assertNotIn('cwd', output.stdout.lower())
                self.assertIn('PYTHONPATH', output.stdout)
                self.assertTrue(str(ROOT) in output.stdout or
                                str(ROOT).replace('\\', '\\\\') in output.stdout)
                if harness == 'claude-code':
                    self.assertIn('claude mcp add --scope user -e PYTHONPATH=', output.stdout)
                    self.assertNotIn('cd ', output.stdout)

    def test_setup_and_version(self):
        snippet = self.run_cli('setup', 'claude-code')
        self.assertEqual(snippet.returncode, 0)
        for token in ('fts-memory', '-m', 'ftsmem'):
            self.assertIn(token, snippet.stdout)
        self.assertNotIn('engram', snippet.stdout.lower())
        listed = self.run_cli('setup', '--list')
        self.assertEqual(listed.returncode, 0)
        for name in ('claude-code', 'opencode', 'codex', 'gemini', 'vscode', 'cursor', 'pi'):
            self.assertIn(name, listed.stdout)
        version = self.run_cli('version')
        self.assertEqual(version.returncode, 0)
        self.assertIn('0.1.0', version.stdout)
