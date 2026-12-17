from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from zipfile import ZipFile

from fastapi.testclient import TestClient

from api import project_workspace_server as workspace
from api.services.tools.project_collaboration.store import Store
from api.services.tools.project_generation.proposal_build import ProposalBuildError


def authorization(token):
    return {'Authorization': 'Bearer ' + token}


def setup_build(tmp_path):
    db = tmp_path / 'workspace.db'
    client = TestClient(workspace.create_app(db, allow_create=True))
    project = client.post('/api/knowledge/projects', json={
        'pid': 'inventory',
        'title': '備品管理',
        'editor_name': '設計担当',
    }).json()
    editor = authorization(project['token'])
    store = Store(db)
    viewer = authorization(store.invite('inventory', '閲覧者', 'viewer'))
    return db, client, editor, viewer, project['document']


def save_sample(client, editor, document):
    document['overview'] = '貸出状況を記録する。'
    document['proposal']['goals'] = '返却予定を共有する'
    document['usecase_items'] = [{
        'id': 'uc_borrow', 'name': '貸し出す', 'actor': '管理者',
        'flow': '備品を選択して貸出先を記録する。',
    }]
    result = client.put('/api/knowledge/projects/inventory', headers=editor, json={
        'version': 1, 'document': document,
    })
    assert result.status_code == 200


def test_generation_download_and_run(tmp_path, monkeypatch):
    db, client, editor, viewer, document = setup_build(tmp_path)
    base = '/api/knowledge/projects/inventory/builds'
    store = Store(db)
    store.create('other')
    outsider = authorization(store.invite('other', '別の編集者', 'editor'))
    save_sample(client, editor, document)

    assert client.post(base, json={'version': 2}).status_code == 401
    assert client.post(base, headers=viewer, json={'version': 2}).status_code == 403
    assert client.get(base, headers=outsider).status_code == 403
    assert client.post(base, headers=editor, json={'version': 1}).status_code == 409
    assert client.get(base + '/2/zip', headers=editor).status_code == 404
    created = client.post(base, headers=editor, json={'version': 2})
    assert created.status_code == 200, created.text
    info = created.json()
    assert info['version'] == 2
    assert info['file_count'] == 17
    assert info['generation'] == 3
    assert client.post(base, headers=editor, json={'version': 2}).json() == info

    client = TestClient(workspace.create_app(db))
    assert client.get(base, headers=viewer).json() == [info]
    assert client.get(base + '/2/zip').status_code == 401
    assert client.get(base + '/2/zip', headers=outsider).status_code == 403
    response = client.get(base + '/2/zip', headers=viewer)
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/zip'
    assert info['filename'] in response.headers['content-disposition']
    top = info['filename'].removesuffix('.zip')
    with ZipFile(BytesIO(response.content)) as bundle:
        assert bundle.testzip() is None
        root = tmp_path / 'generated' / top
        snapshot = json.loads(bundle.read(f'{top}/proposal.json'))
        assert snapshot['source_version'] == 2
        assert snapshot['document']['proposal']['goals'] == '返却予定を共有する'
        assert '貸し出す' in bundle.read(f'{top}/PROPOSAL.md').decode()
        assert all(not name.endswith('.db') for name in bundle.namelist())
        bundle.extractall(root.parent)

    monkeypatch.syspath_prepend(str(root))
    spec = spec_from_file_location('generated_inventory', root / 'app.py')
    generated = module_from_spec(spec)
    spec.loader.exec_module(generated)
    prototype = TestClient(generated.app)
    assert prototype.get('/').status_code == 200
    assert prototype.get('/api/plan').json()['completed'] == []
    assert prototype.put('/api/use-cases/unknown/completion', json={'done': True}).status_code == 404
    assert prototype.put('/api/use-cases/uc_borrow/completion', json={'done': True}).status_code == 200
    assert prototype.get('/api/plan').json()['completed'] == ['uc_borrow']


def test_failed_generation_is_retryable(tmp_path, monkeypatch):
    _, client, editor, _, document = setup_build(tmp_path)
    base = '/api/knowledge/projects/inventory/builds'
    save_sample(client, editor, document)

    def failed_build(*args):
        raise ProposalBuildError('生成プロジェクトの検証に失敗しました。')

    with monkeypatch.context() as patched:
        patched.setattr(workspace, 'build_proposal', failed_build)
        assert client.post(base, headers=editor, json={'version': 2}).status_code == 502
        assert client.get(base, headers=editor).json() == []
    assert client.post(base, headers=editor, json={'version': 2}).status_code == 200


def test_generated_crud_and_state_transition(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import sqlite3

    db, client, editor, viewer, document = setup_build(tmp_path)
    document['classes'] = [{
        'id': 'c_loan', 'name': '備品貸出',
        'attributes': ['備品名:text!', '数量:int>=1!', '状態:enum(貸出中|返却済)=貸出中', '返却予定:date'],
    }]
    document['screens'] = [{'id': 'scr_loans', 'name': '貸出管理', 'action': '備品を登録する'}]
    document['endpoints'] = [
        {'id': 'api_list', 'method': 'GET', 'path': '/api/loans'},
        {'id': 'api_read', 'method': 'GET', 'path': '/api/loans/{loanId}'},
        {'id': 'api_new', 'method': 'POST', 'path': '/api/loans'},
        {'id': 'api_edit', 'method': 'PATCH', 'path': '/api/loans/{id}'},
        {'id': 'api_delete', 'method': 'DELETE', 'path': '/api/loans/{id}'},
        {'id': 'api_return', 'method': 'POST', 'path': '/api/loans/{id}/return',
         'transition': {'field': '状態', 'from_value': '貸出中', 'to_value': '返却済'}},
        {'id': 'api_bad', 'method': 'POST', 'path': '/api/loans/{id}/notify'},
        {'id': 'api_reserved', 'method': 'GET', 'path': '/api/plan'},
    ]
    document['traces'] = [
        {'usecase_id': 'uc_borrow', 'target_type': kind, 'target_id': key}
        for kind, key in [('class', 'c_loan'), ('screen', 'scr_loans'),
                          ('api', 'api_new'), ('api', 'api_return')]
    ]
    save_sample(client, editor, document)
    base = '/api/knowledge/projects/inventory/builds'
    with sqlite3.connect(db) as connection:
        connection.execute(
            'INSERT INTO project_builds (project, version, filename, file_count, content) VALUES (?,?,?,?,?)',
            ('inventory', 2, 'old.zip', 8, b'legacy-archive'),
        )
    result = client.post(base, headers=editor, json={'version': 2})
    assert result.status_code == 200, result.text
    info = result.json()
    assert info['api_count'] == 6
    assert {issue['path'] for issue in info['issues']} == {'/api/loans/{id}/notify', '/api/plan'}
    assert [item['generation'] for item in client.get(base, headers=viewer).json()] == [3, 1]
    assert client.get(base + '/2/zip?generation=1', headers=viewer).content == b'legacy-archive'
    response = client.get(base + '/2/zip?generation=3', headers=viewer)
    assert client.get(base + '/2/zip', headers=viewer).content == response.content
    with ZipFile(BytesIO(response.content)) as bundle:
        bundle.extractall(tmp_path)
    root = tmp_path / info['filename'].removesuffix('.zip')
    spec = spec_from_file_location('generated_business', root / 'app.py')
    generated = module_from_spec(spec)
    monkeypatch.syspath_prepend(str(root))
    spec.loader.exec_module(generated)
    app = TestClient(generated.app)
    assert app.get('/api/loans').json() == []
    invalid = {'備品名': 'ノートPC', '数量': 0}
    assert app.post('/api/loans', json=invalid).status_code == 422
    assert app.post('/api/loans', json={**invalid, '数量': 3, '状態': '返却済'}).status_code == 422
    assert app.post('/api/loans', json={**invalid, '数量': 3, '返却予定': '2026-02-30'}).status_code == 422
    created = app.post('/api/loans', json={**invalid, '数量': 3, '返却予定': '2026-02-28'})
    assert created.status_code == 201
    data = created.json()
    assert data['状態'] == '貸出中'
    path = f'/api/loans/{data["id"]}'
    assert app.get(path).json() == data
    assert app.patch(path, json={'状態': '返却済'}).status_code == 422
    assert app.patch(path, json={'数量': 5}).json()['数量'] == 5

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: app.post(path + '/return').status_code, range(2)))
    assert sorted(results) == [200, 409]
    assert app.get(path).json()['状態'] == '返却済'
    assert app.get('/api/loans').json()[0]['数量'] == 5
    assert app.post(path + '/notify').status_code == 404
    assert app.delete(path).status_code == 204
    assert app.get(path).status_code == 404
