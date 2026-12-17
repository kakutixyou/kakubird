import sqlite3

from fastapi.testclient import TestClient

from api.project_workspace_server import create_app
from api.services.tools.project_collaboration.store import Store


PROJECT = {'pid': 'planning', 'title': '企画書', 'editor_name': '編集者'}


def test_creation_is_opt_in(tmp_path):
    client = TestClient(create_app(tmp_path / 'workspace.db'))
    assert client.get('/api/project-workspace/settings').json()['allow_create'] is False
    assert client.post('/api/knowledge/projects', json=PROJECT).status_code == 404


def test_create_and_save_proposal(tmp_path):
    db = tmp_path / 'workspace.db'
    client = TestClient(create_app(db, allow_create=True))
    base = '/api/knowledge/projects'

    assert client.get('/api/project-workspace/settings').json()['allow_create'] is True
    assert client.post(base, json={**PROJECT, 'pid': 'with spaces'}).status_code == 422
    assert client.post(base, json={**PROJECT, 'title': '    '}).status_code == 422
    created = client.post(base, json=PROJECT)
    assert created.status_code == 201
    assert client.post(base, json=PROJECT).status_code == 409

    data = created.json()
    assert data['version'] == 1
    assert data['document']['proposal']['title'] == '企画書'
    editor = {'Authorization': 'Bearer ' + data['token']}
    viewer = {'Authorization': 'Bearer ' + Store(db).invite('planning', '閲覧者', 'viewer')}
    url = base + '/planning'
    document = data['document']
    document['proposal']['acceptance'] = '保存した企画書を読み直せる'
    document['usecase_items'] = [{'id': 'uc_open', 'name': '開く', 'actor': '編集者'}]
    edit = {'version': 1, 'document': document}

    assert client.put(url, headers=viewer, json=edit).status_code == 403
    assert client.put(url, headers=editor, json=edit).json() == {'version': 2}
    assert client.put(url, headers=editor, json=edit).status_code == 409
    saved = client.get(url, headers=viewer).json()
    assert saved['document']['proposal'] == document['proposal']
    assert saved['document']['usecase_items'][0]['id'] == 'uc_open'
    assert client.get(url + '/history', headers=viewer).json()[0]['actor'] == '編集者'


def test_v03_data_gets_empty_proposal(tmp_path):
    db = tmp_path / 'old.db'
    store = Store(db)
    store.create('planning')
    token = store.invite('planning', '編集者', 'editor')
    with sqlite3.connect(db) as connection:
        connection.execute(
            'UPDATE projects SET content=? WHERE id=?',
            ('{"overview":"旧版の概要","usecases":"旧版のメモ"}', 'planning'),
        )

    client = TestClient(create_app(db))
    headers = {'Authorization': 'Bearer ' + token}
    url = '/api/knowledge/projects/planning'
    data = client.get(url, headers=headers).json()
    assert data['document']['overview'] == '旧版の概要'
    assert data['document']['usecases'] == '旧版のメモ'
    assert data['document']['proposal']['title'] == ''
    data['document']['proposal']['title'] = '更新後'
    assert client.put(url, headers=headers, json={
        'version': data['version'], 'document': data['document'],
    }).status_code == 200
    assert client.get(url, headers=headers).json()['document']['overview'] == '旧版の概要'


def test_history_details_and_older_client_save(tmp_path):
    db = tmp_path / 'workspace.db'
    client = TestClient(create_app(db, allow_create=True))
    base = '/api/knowledge/projects'
    created = client.post(base, json=PROJECT).json()
    editor = {'Authorization': 'Bearer ' + created['token']}
    store = Store(db)
    viewer = {'Authorization': 'Bearer ' + store.invite('planning', '閲覧者', 'viewer')}
    store.create('other')
    url = base + '/planning'
    document = created['document']
    document['proposal']['goals'] = '手順を共有する'
    assert client.put(url, headers=editor, json={'version': 1, 'document': document}).status_code == 200
    document.pop('proposal')
    document['overview'] = '旧版クライアントで更新'
    assert client.put(url, headers=editor, json={'version': 2, 'document': document}).status_code == 200
    assert client.get(url, headers=viewer).json()['document']['proposal']['goals'] == '手順を共有する'

    revision = url + '/history/2'
    assert client.get(revision).status_code == 401
    assert client.get(revision.replace('planning', 'other'), headers=viewer).status_code == 403
    assert client.get(url + '/history/1', headers=viewer).status_code == 404
    result = client.get(revision, headers=viewer).json()
    assert result['document']['overview'] == ''
    assert result['document']['proposal']['goals'] == '手順を共有する'


def test_workflow_retry_and_older_editor_roundtrip(tmp_path):
    db = tmp_path / 'workspace.db'
    store = Store(db)
    store.create('planning')
    auth = {'Authorization': 'Bearer ' + store.invite('planning', '編集者', 'editor')}
    client = TestClient(create_app(db))
    base = '/api/knowledge/projects/planning'
    document = client.get(base, headers=auth).json()['document']
    steps = [
        {'id': 'step_retry', 'label': '繰り返し開始', 'lane': 'customer', 'kind': 'retry', 'next_id': 'step_check'},
        {'id': 'step_check', 'label': '認証結果', 'lane': 'system', 'kind': 'decision',
         'next_id': 'step_ok', 'failure_id': 'step_retry'},
        {'id': 'step_ok', 'label': 'OK', 'lane': 'system', 'kind': 'end'},
    ]
    case = {'id': 'uc_login', 'name': 'ログイン', 'actor': '顧客', 'workflow': steps}
    document['usecase_items'] = [case]
    assert client.put(base, headers=auth, json={'version': 1, 'document': document}).status_code == 200
    case.pop('workflow')
    assert client.put(base, headers=auth, json={'version': 2, 'document': document}).status_code == 200
    saved = client.get(base, headers=auth).json()
    assert saved['document']['usecase_items'][0]['workflow'][1]['failure_id'] == 'step_retry'
    case['workflow'] = steps[1:]
    assert client.put(base, headers=auth, json={'version': 3, 'document': document}).status_code == 422
    case['workflow'] = []
    assert client.put(base, headers=auth, json={'version': 3, 'document': document}).status_code == 200
    assert client.get(base, headers=auth).json()['document']['usecase_items'][0]['workflow'] == []
