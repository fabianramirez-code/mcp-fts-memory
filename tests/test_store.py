import os
import tempfile
import unittest
from unittest.mock import patch

from ftsmem.store import Store, default_db_path, detect_project, suggest_topic_key


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, 'one', 'data.db'))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def save(self, title='Hello', content='Useful text', **kwargs):
        return self.store.save_observation(title, content, project='demo', **kwargs)

    def test_save_upsert_update_pin_delete(self):
        first = self.save(topic_key='notes/hello')
        self.assertFalse(first['updated'])
        second = self.save('Changed', 'New content', topic_key='notes/hello')
        self.assertTrue(second['updated'])
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(self.store.get_observation(first['id'])['revision_count'], 1)
        self.assertEqual(len(self.store.search('Changed')), 1)
        self.store.update_observation(first['id'], content='Revised')
        self.assertEqual(self.store.get_observation(first['id'])['content'], 'Revised')
        self.store.pin_observation(first['id'])
        self.assertEqual(self.store.get_observation(first['id'])['pinned'], 1)
        self.store.unpin_observation(first['id'])
        self.assertEqual(self.store.get_observation(first['id'])['pinned'], 0)
        self.store.delete_observation(first['id'])
        self.assertEqual(self.store.search('Changed'), [])
        self.assertEqual(self.store.context('demo')['observations'], [])
        self.assertIsNotNone(self.store.get_observation(first['id'])['deleted_at'])
        self.store.delete_observation(first['id'], hard=True)
        self.assertIsNone(self.store.get_observation(first['id']))

    def test_validation_and_filters(self):
        with self.assertRaisesRegex(ValueError, 'scope'):
            self.save(scope='private')
        with self.assertRaisesRegex(ValueError, 'title'):
            self.save(title=' ')
        with self.assertRaisesRegex(ValueError, 'content'):
            self.save(content=' ')
        self.assertEqual(self.store.stats()['observations'], 0)
        self.save(type='decision', scope='global')
        self.assertEqual(len(self.store.search('Useful', project='demo', type='decision', scope='global')), 1)
        self.assertEqual(self.store.search('Useful', scope='personal'), [])
        self.assertEqual(self.store.list_projects(), ['demo'])

    def test_sanitizer(self):
        self.save('foo bar', 'a AND x')
        for query in ('foo "bar', 'a AND (', '-x*', '"', '('):
            self.assertIsInstance(self.store.search(query), list)
            self.assertIsInstance(self.store.search_prompts(query), list)

    def test_sessions_context_timeline_prompts(self):
        sid = self.store.session_start('demo')
        ids = [self.save(str(i), 'timeline', session_id=sid)['id'] for i in range(3)]
        self.store.pin_observation(ids[0])
        ctx = self.store.context('demo', limit=2, max_chars=1000)
        self.assertEqual(ctx['observations'][0]['id'], ids[0])
        self.assertLessEqual(len(str(self.store.context('demo', limit=2, max_chars=200))), 200)
        self.assertEqual([o['id'] for o in self.store.timeline(ids[1], before=1, after=1)], ids)
        prompt = self.store.save_prompt('some distinctive prompt', session_id=sid, project='demo')
        self.assertEqual(self.store.search_prompts('distinctive')[0]['id'], prompt['id'])
        summary = self.store.session_summary(sid, 'Summary', 'Session finished')
        self.assertEqual(self.store.get_observation(summary['id'])['type'], 'session_summary')
        self.store.session_end(sid)
        self.assertIsNotNone(self.store.context('demo')['sessions'][0]['ended_at'])

    def test_import_replaces_fts_entries(self):
        old = self.save('Observation', 'alpha')
        old_prompt = self.store.save_prompt('alpha', project='demo')
        source = Store(os.path.join(self.tmp.name, 'source.db'))
        try:
            new = source.save_observation('Observation', 'beta', project='demo')
            new_prompt = source.save_prompt('beta', project='demo')
            self.assertEqual(old['id'], new['id'])
            self.assertEqual(old_prompt['id'], new_prompt['id'])
            self.assertEqual(len(self.store.search('alpha')), 1)
            self.assertEqual(len(self.store.search_prompts('alpha')), 1)
            self.store.import_all(source.export_all())
            self.assertEqual(self.store.search('alpha'), [])
            self.assertEqual(self.store.search_prompts('alpha'), [])
            self.assertEqual([row['id'] for row in self.store.search('beta')], [old['id']])
            self.assertEqual([row['id'] for row in self.store.search_prompts('beta')], [old_prompt['id']])
        finally:
            source.close()

    def test_roundtrip_paths_and_migration(self):
        self.save(topic_key='architecture/auth')
        self.store.save_prompt('question', project='demo')
        data = self.store.export_all()
        other = Store(os.path.join(self.tmp.name, 'fresh.db'))
        try:
            other.import_all(data)
            self.assertEqual(other.export_all(), data)
            other.import_all(data)
            self.assertEqual(other.stats()['observations'], 1)
            self.assertEqual(len(other.search('Hello')), 1)
        finally:
            other.close()
        self.assertEqual(suggest_topic_key('architecture', 'Auth Model', ''), 'architecture/auth-model')
        with patch.dict(os.environ, {'FTSMEM_PROJECT': 'My Project', 'FTSMEM_DATA_DIR': self.tmp.name}):
            self.assertEqual(detect_project(self.tmp.name), 'my project')
            self.assertEqual(default_db_path(), os.path.join(self.tmp.name, 'ftsmem.db'))
        self.assertEqual(detect_project(self.tmp.name), os.path.basename(self.tmp.name).lower())
