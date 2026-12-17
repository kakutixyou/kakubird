import hashlib, json, secrets, sqlite3
from contextlib import contextmanager
from pathlib import Path
from .model import Document

class Store:
    def __init__(self,path):
        self.path=Path(path)
        with self.connect() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, version INTEGER NOT NULL, content TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS members(digest TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id), role TEXT NOT NULL CHECK(role IN ('editor','viewer')), name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS revisions(project TEXT NOT NULL REFERENCES projects(id), version INTEGER NOT NULL, content TEXT NOT NULL, actor TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(project,version));
            CREATE TABLE IF NOT EXISTS project_builds (
                project TEXT NOT NULL REFERENCES projects(id),
                version INTEGER NOT NULL,
                filename TEXT NOT NULL,
                file_count INTEGER NOT NULL,
                content BLOB NOT NULL,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(project, version)
            );
            CREATE TABLE IF NOT EXISTS project_build_outputs (
                project TEXT NOT NULL REFERENCES projects(id),
                version INTEGER NOT NULL,
                generation INTEGER NOT NULL,
                filename TEXT NOT NULL,
                file_count INTEGER NOT NULL,
                api_count INTEGER NOT NULL,
                issues_json TEXT NOT NULL,
                content BLOB NOT NULL,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(project, version, generation)
            );
            CREATE VIEW IF NOT EXISTS available_project_builds AS
                SELECT project, version, 1 AS generation, filename, file_count, 0 AS api_count,
                       '[]' AS issues_json, content, created FROM project_builds
                UNION ALL
                SELECT project, version, generation, filename, file_count, api_count,
                       issues_json, content, created FROM project_build_outputs;''')
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=5); c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        try:
            with c: yield c
        finally: c.close()
    def create(self,pid):
        with self.connect() as c: c.execute('INSERT INTO projects VALUES(?,1,?)',(pid,Document().model_dump_json()))
    def create_with_editor(self, pid, title, name):
        document = Document(proposal={'title': title})
        token = secrets.token_urlsafe(32)
        with self.connect() as connection:
            result = connection.execute(
                'INSERT INTO projects VALUES(?,1,?) ON CONFLICT(id) DO NOTHING',
                (pid, document.model_dump_json()),
            )
            if result.rowcount == 0:
                return None
            connection.execute(
                'INSERT INTO members VALUES(?,?,?,?)',
                (self.digest(token), pid, 'editor', name),
            )
        return {'pid': pid, 'token': token, 'version': 1, 'role': 'editor',
                'document': document.model_dump()}

    def invite(self,pid,name,role):
        token=secrets.token_urlsafe(32)
        with self.connect() as c: c.execute('INSERT INTO members VALUES(?,?,?,?)',(self.digest(token),pid,role,name))
        return token
    @staticmethod
    def digest(token): return hashlib.sha256(token.encode()).hexdigest()
    def member(self,pid,token):
        with self.connect() as c: return c.execute('SELECT role,name FROM members WHERE project=? AND digest=?',(pid,self.digest(token))).fetchone()
    def read(self,pid):
        with self.connect() as c:
            r=c.execute('SELECT version,content FROM projects WHERE id=?',(pid,)).fetchone()
            return {'version':r['version'],'document':Document.model_validate_json(r['content']).model_dump()}
    def save(self,pid,version,doc,actor):
        with self.connect() as c:
            design_fields = {'proposal', 'hardware', 'timing', 'source_files', 'source_draft'} - doc.model_fields_set
            node_fields = {'layer', 'role', 'source_ref'}
            missing_layers = any(node_fields - item.model_fields_set for item in doc.classes)
            missing_workflow = any('workflow' not in item.model_fields_set for item in doc.usecase_items)
            if design_fields or missing_workflow or missing_layers:
                current = c.execute(
                    'SELECT content FROM projects WHERE id=? AND version=?',
                    (pid, version),
                ).fetchone()
                if current is None:
                    return False
                saved = Document.model_validate_json(current['content'])
                # Older editors omit these fields. Preserve saved content unless explicitly replaced.
                updates = {key: getattr(saved, key) for key in design_fields}
                if missing_layers:
                    by_class = {item.id: item for item in saved.classes}
                    updates['classes'] = [
                        item.model_copy(update={
                            key: getattr(by_class[item.id], key) for key in node_fields - item.model_fields_set
                        }) if item.id in by_class else item
                        for item in doc.classes
                    ]
                if missing_workflow:
                    by_id = {item.id: item.workflow for item in saved.usecase_items}
                    updates['usecase_items'] = [
                        item if 'workflow' in item.model_fields_set else
                        item.model_copy(update={'workflow': by_id.get(item.id, [])})
                        for item in doc.usecase_items
                    ]
                doc = doc.model_copy(update=updates)
            data=doc.model_dump_json()
            cur=c.execute('UPDATE projects SET version=version+1,content=? WHERE id=? AND version=?',(data,pid,version))
            if not cur.rowcount: return False
            c.execute('INSERT INTO revisions(project,version,content,actor) VALUES(?,?,?,?)',(pid,version+1,data,actor))
            return True
    def history(self,pid):
        with self.connect() as c: return [dict(r) for r in c.execute('SELECT version,actor,created FROM revisions WHERE project=? ORDER BY version DESC LIMIT 100',(pid,))]

    def revision(self, pid, version):
        with self.connect() as connection:
            row = connection.execute(
                'SELECT version, content, actor, created FROM revisions WHERE project=? AND version=?',
                (pid, version),
            ).fetchone()
        if row is None:
            return None
        return {
            'version': row['version'],
            'actor': row['actor'],
            'created': row['created'],
            'document': Document.model_validate_json(row['content']).model_dump(),
        }


    _BUILD_METADATA = 'version, generation, filename, file_count, api_count, issues_json, created'

    @staticmethod
    def _build_metadata(row):
        data = dict(row)
        data['issues'] = json.loads(data.pop('issues_json'))
        return data

    def builds(self, pid):
        with self.connect() as connection:
            rows = connection.execute(
                f'SELECT {self._BUILD_METADATA} FROM available_project_builds '
                'WHERE project=? ORDER BY version DESC, generation DESC', (pid,),
            )
            return [self._build_metadata(row) for row in rows]

    def build(self, pid, version, *, generation=None, include_zip=False):
        columns = self._BUILD_METADATA
        if include_zip:
            columns += ', content'
        sql = f'SELECT {columns} FROM available_project_builds WHERE project=? AND version=?'
        args = (pid, version)
        if generation is not None:
            sql += ' AND generation=?'
            args += (generation,)
        with self.connect() as connection:
            row = connection.execute(sql + ' ORDER BY generation DESC LIMIT 1', args).fetchone()
            return self._build_metadata(row) if row else None

    def save_build(self, pid, version, generation, filename, file_count, api_count, issues, content):
        with self.connect() as connection:
            connection.execute(
                'INSERT INTO project_build_outputs '
                '(project, version, generation, filename, file_count, api_count, issues_json, content) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project, version, generation) DO NOTHING',
                (pid, version, generation, filename, file_count, api_count, json.dumps(issues), content),
            )
        return self.build(pid, version, generation=generation)
