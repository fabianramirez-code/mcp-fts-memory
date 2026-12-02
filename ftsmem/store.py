"""SQLite-backed local memory store. All public results are JSON-serializable."""

import os
import re
import sqlite3
import threading
from pathlib import Path


SCOPES = ('project', 'personal', 'global')


def default_db_path():
    return os.path.join(os.path.expanduser(os.environ.get('FTSMEM_DATA_DIR', '~/.ftsmem')), 'ftsmem.db')


def detect_project(cwd=None):
    override = os.environ.get('FTSMEM_PROJECT', '').strip()
    if override:
        return override.lower()
    path = Path(cwd or os.getcwd()).resolve()
    for folder in (path, *path.parents):
        if (folder / '.git').exists():
            return folder.name.lower()
    return path.name.lower()


def suggest_topic_key(type, title, content=''):
    family = re.sub(r'[^a-z0-9]+', '-', (type or 'memory').lower()).strip('-') or 'memory'
    slug = re.sub(r'[^a-z0-9]+', '-', (title or content or 'untitled').lower()).strip('-') or 'untitled'
    return family + '/' + slug


def _required(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(name + ' must not be empty')
    return value.strip()


def _scope(value):
    if value not in SCOPES:
        raise ValueError('invalid scope: expected project, personal, or global')
    return value


def _query(value):
    # Quoted individual words prevent user-controlled FTS operators and syntax.
    words = re.findall(r'\w+', value or '', flags=re.UNICODE)
    return ' OR '.join('"' + word.replace('"', '""') + '"' for word in words)


class Store:
    def __init__(self, db_path=None):
        self.db_path = os.path.expanduser(os.fspath(db_path or default_db_path()))
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self._lock, self.db:
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA foreign_keys=ON')
            # REPLACE must fire delete triggers to remove old FTS tokens on import.
            self.db.execute('PRAGMA recursive_triggers=ON')
            self.db.executescript('''
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY, project TEXT NOT NULL, started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    ended_at TEXT);
                CREATE TABLE IF NOT EXISTS observations (
                    id INTEGER PRIMARY KEY, session_id INTEGER, project TEXT NOT NULL DEFAULT '',
                    scope TEXT NOT NULL DEFAULT 'project', type TEXT NOT NULL DEFAULT 'memory',
                    title TEXT NOT NULL, content TEXT NOT NULL, topic_key TEXT,
                    revision_count INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, deleted_at TEXT);
                CREATE UNIQUE INDEX IF NOT EXISTS observations_topic ON observations(project,scope,topic_key)
                    WHERE topic_key IS NOT NULL AND deleted_at IS NULL;
                CREATE TABLE IF NOT EXISTS user_prompts (
                    id INTEGER PRIMARY KEY, session_id INTEGER, project TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE VIRTUAL TABLE IF NOT EXISTS observations_fts USING fts5(title,content,type,topic_key,
                    content='observations',content_rowid='id');
                CREATE VIRTUAL TABLE IF NOT EXISTS prompts_fts USING fts5(content,
                    content='user_prompts',content_rowid='id');
                CREATE TRIGGER IF NOT EXISTS obs_insert AFTER INSERT ON observations WHEN new.deleted_at IS NULL BEGIN
                    INSERT INTO observations_fts(rowid,title,content,type,topic_key)
                    VALUES(new.id,new.title,new.content,new.type,new.topic_key);
                END;
                CREATE TRIGGER IF NOT EXISTS obs_delete AFTER DELETE ON observations WHEN old.deleted_at IS NULL BEGIN
                    INSERT INTO observations_fts(observations_fts,rowid,title,content,type,topic_key)
                    VALUES('delete',old.id,old.title,old.content,old.type,old.topic_key);
                END;
                CREATE TRIGGER IF NOT EXISTS obs_update AFTER UPDATE ON observations BEGIN
                    INSERT INTO observations_fts(observations_fts,rowid,title,content,type,topic_key)
                    SELECT 'delete',old.id,old.title,old.content,old.type,old.topic_key WHERE old.deleted_at IS NULL;
                    INSERT INTO observations_fts(rowid,title,content,type,topic_key)
                    SELECT new.id,new.title,new.content,new.type,new.topic_key WHERE new.deleted_at IS NULL;
                END;
                CREATE TRIGGER IF NOT EXISTS prompt_insert AFTER INSERT ON user_prompts BEGIN
                    INSERT INTO prompts_fts(rowid,content) VALUES(new.id,new.content);
                END;
                CREATE TRIGGER IF NOT EXISTS prompt_delete AFTER DELETE ON user_prompts BEGIN
                    INSERT INTO prompts_fts(prompts_fts,rowid,content) VALUES('delete',old.id,old.content);
                END;
                CREATE TRIGGER IF NOT EXISTS prompt_update AFTER UPDATE ON user_prompts BEGIN
                    INSERT INTO prompts_fts(prompts_fts,rowid,content) VALUES('delete',old.id,old.content);
                    INSERT INTO prompts_fts(rowid,content) VALUES(new.id,new.content);
                END;
            ''')

    def close(self):
        with self._lock:
            self.db.close()

    def _one(self, sql, args=()):
        row = self.db.execute(sql, args).fetchone()
        return dict(row) if row else None

    def _rows(self, sql, args=()):
        return [dict(row) for row in self.db.execute(sql, args).fetchall()]

    def save_observation(self, title, content, type='memory', scope='project', project='', topic_key=None, session_id=None):
        title, content, type = _required(title, 'title'), _required(content, 'content'), _required(type, 'type')
        _scope(scope)
        if topic_key is not None:
            topic_key = _required(topic_key, 'topic_key')
        with self._lock, self.db:
            existing = (self._one('SELECT id FROM observations WHERE project=? AND scope=? AND topic_key=? AND deleted_at IS NULL',
                                  (project, scope, topic_key)) if topic_key else None)
            if existing:
                oid = existing['id']
                self.db.execute('''UPDATE observations SET title=?,content=?,type=?,session_id=?,
                    revision_count=revision_count+1,updated_at=CURRENT_TIMESTAMP WHERE id=?''',
                    (title, content, type, session_id, oid))
            else:
                oid = self.db.execute('''INSERT INTO observations
                    (title,content,type,scope,project,topic_key,session_id) VALUES(?,?,?,?,?,?,?)''',
                    (title, content, type, scope, project, topic_key, session_id)).lastrowid
            return dict(self._one('SELECT * FROM observations WHERE id=?', (oid,)), updated=bool(existing))

    def get_observation(self, observation_id):
        with self._lock:
            return self._one('SELECT * FROM observations WHERE id=?', (observation_id,))

    def update_observation(self, observation_id, **changes):
        allowed = {'title', 'content', 'type', 'scope', 'project', 'topic_key', 'session_id'}
        if not changes or set(changes) - allowed:
            raise ValueError('invalid or empty observation update')
        for key in ('title', 'content', 'type'):
            if key in changes:
                changes[key] = _required(changes[key], key)
        if 'scope' in changes:
            _scope(changes['scope'])
        if 'topic_key' in changes and changes['topic_key'] is not None:
            changes['topic_key'] = _required(changes['topic_key'], 'topic_key')
        with self._lock, self.db:
            if not self._one('SELECT id FROM observations WHERE id=? AND deleted_at IS NULL', (observation_id,)):
                raise ValueError('observation not found')
            columns = ','.join(key + '=?' for key in changes)
            self.db.execute('UPDATE observations SET ' + columns + ',revision_count=revision_count+1,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                            (*changes.values(), observation_id))
            return self.get_observation(observation_id)

    def delete_observation(self, observation_id, hard=False):
        with self._lock, self.db:
            if hard:
                cur = self.db.execute('DELETE FROM observations WHERE id=?', (observation_id,))
            else:
                cur = self.db.execute('UPDATE observations SET deleted_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE id=? AND deleted_at IS NULL', (observation_id,))
            return cur.rowcount > 0

    def pin_observation(self, observation_id, pinned=True):
        with self._lock, self.db:
            cur = self.db.execute('UPDATE observations SET pinned=? WHERE id=? AND deleted_at IS NULL', (int(bool(pinned)), observation_id))
            return cur.rowcount > 0

    def unpin_observation(self, observation_id):
        return self.pin_observation(observation_id, False)

    def search(self, query, project=None, type=None, scope=None, limit=20):
        if scope is not None:
            _scope(scope)
        q = _query(query)
        if not q:
            return []
        sql = '''SELECT o.*,bm25(observations_fts) AS rank FROM observations_fts
            JOIN observations o ON o.id=observations_fts.rowid
            WHERE observations_fts MATCH ? AND o.deleted_at IS NULL'''
        args = [q]
        for field, value in (('project', project), ('type', type), ('scope', scope)):
            if value is not None:
                sql += ' AND o.' + field + '=?'
                args.append(value)
        with self._lock:
            return self._rows(sql + ' ORDER BY rank,o.id DESC LIMIT ?', (*args, max(0, int(limit))))

    def context(self, project=None, limit=20, max_chars=12000):
        limit, max_chars = max(0, int(limit)), max(0, int(max_chars))
        with self._lock:
            clause = ' WHERE project=?' if project is not None else ''
            args = (project,) if project is not None else ()
            sessions = self._rows('SELECT * FROM sessions' + clause + ' ORDER BY started_at DESC,id DESC LIMIT ?', (*args, limit))
            obs_clause = ' WHERE deleted_at IS NULL' + (' AND project=?' if project is not None else '')
            observations = self._rows('SELECT * FROM observations' + obs_clause +
                                      ' ORDER BY pinned DESC,created_at DESC,id DESC LIMIT ?', (*args, limit))
            result = {'sessions': [], 'observations': []}
            for row in observations:
                candidate = {'sessions': result['sessions'], 'observations': result['observations'] + [row]}
                if len(str(candidate)) - len(row['content']) > max_chars:
                    continue
                result['observations'].append(dict(row, content=row['content'][:max(0, max_chars - len(str(candidate)) + len(row['content']))]))
            for row in sessions:
                candidate = {'sessions': result['sessions'] + [row], 'observations': result['observations']}
                if len(str(candidate)) <= max_chars:
                    result['sessions'].append(row)
            return result

    def timeline(self, observation_id, before=5, after=5):
        with self._lock:
            anchor = self._one('SELECT id,created_at,project FROM observations WHERE id=? AND deleted_at IS NULL', (observation_id,))
            if anchor is None:
                return []
            base = ' FROM observations WHERE project=? AND deleted_at IS NULL AND '
            time, oid, project = anchor['created_at'], anchor['id'], anchor['project']
            prior = self._rows('SELECT *' + base + '(created_at<? OR (created_at=? AND id<?)) ORDER BY created_at DESC,id DESC LIMIT ?',
                               (project, time, time, oid, max(0, int(before))))
            later = self._rows('SELECT *' + base + '(created_at>? OR (created_at=? AND id>?)) ORDER BY created_at,id LIMIT ?',
                               (project, time, time, oid, max(0, int(after))))
            return prior[::-1] + [self.get_observation(oid)] + later

    def session_start(self, project=''):
        with self._lock, self.db:
            return self.db.execute('INSERT INTO sessions(project) VALUES(?)', (project,)).lastrowid

    def session_end(self, session_id):
        with self._lock, self.db:
            return self.db.execute('UPDATE sessions SET ended_at=CURRENT_TIMESTAMP WHERE id=?', (session_id,)).rowcount > 0

    def session_summary(self, session_id, title, content, scope='project'):
        with self._lock:
            session = self._one('SELECT project FROM sessions WHERE id=?', (session_id,))
            if not session:
                raise ValueError('session not found')
            return self.save_observation(title, content, type='session_summary', scope=scope,
                                         project=session['project'], session_id=session_id)

    def save_prompt(self, content, session_id=None, project=''):
        content = _required(content, 'content')
        with self._lock, self.db:
            pid = self.db.execute('INSERT INTO user_prompts(content,session_id,project) VALUES(?,?,?)',
                                  (content, session_id, project)).lastrowid
            return self._one('SELECT * FROM user_prompts WHERE id=?', (pid,))

    def search_prompts(self, query, project=None, limit=20):
        q = _query(query)
        if not q:
            return []
        sql = '''SELECT p.*,bm25(prompts_fts) AS rank FROM prompts_fts
            JOIN user_prompts p ON p.id=prompts_fts.rowid WHERE prompts_fts MATCH ?'''
        args = [q]
        if project is not None:
            sql += ' AND p.project=?'
            args.append(project)
        with self._lock:
            return self._rows(sql + ' ORDER BY rank,p.id DESC LIMIT ?', (*args, max(0, int(limit))))

    def suggest_topic_key(self, type, title, content=''):
        return suggest_topic_key(type, title, content)

    def stats(self):
        with self._lock:
            return {name: self.db.execute('SELECT count(*) FROM ' + table + where).fetchone()[0]
                    for name, table, where in (('observations', 'observations', ' WHERE deleted_at IS NULL'),
                                               ('sessions', 'sessions', ''), ('prompts', 'user_prompts', ''))}

    def list_projects(self):
        with self._lock:
            return [row[0] for row in self.db.execute('''SELECT project FROM (
                SELECT project FROM observations WHERE deleted_at IS NULL UNION
                SELECT project FROM sessions UNION SELECT project FROM user_prompts)
                WHERE project != '' ORDER BY project''')]

    def detect_project(self, cwd=None):
        return detect_project(cwd)

    def export_all(self):
        with self._lock:
            return {table: self._rows('SELECT * FROM ' + table + ' ORDER BY id')
                    for table in ('sessions', 'observations', 'user_prompts')}

    def import_all(self, data):
        tables = ('sessions', 'observations', 'user_prompts')
        if not isinstance(data, dict) or any(not isinstance(data.get(t, []), list) for t in tables):
            raise ValueError('invalid import data')
        with self._lock, self.db:
            for table in tables:
                for row in data.get(table, []):
                    if not isinstance(row, dict) or not row or set(row) - set(self._columns(table)):
                        raise ValueError('invalid import row')
                    keys = list(row)
                    self.db.execute('INSERT OR REPLACE INTO ' + table + ' (' + ','.join(keys) + ') VALUES (' + ','.join('?' for _ in keys) + ')',
                                    tuple(row[k] for k in keys))

    def _columns(self, table):
        return [row[1] for row in self.db.execute('PRAGMA table_info(' + table + ')')]
