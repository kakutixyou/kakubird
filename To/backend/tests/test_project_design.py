from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.project_workspace_server import create_app
from api.services.tools.project_collaboration.model import Document
from api.services.tools.project_collaboration.store import Store
from api.services.tools.project_design.source_analysis import UploadedSource, analyze_file

PYTHON = """from fastapi import FastAPI
raise RuntimeError("must never be executed")
class Repository:
    pass
class SqlRepository(Repository):
    table: str
@app.get("/loans/{id}")
def load(id):
    return id
"""
RUST = """use crate::domain::Loan;
struct Loan { id: u64 }
trait Persist {}
impl Persist for Loan {}
fn routers() { Router::new().route("/loans", get(list).post(create)); }
"""
KOTLIN = """open class Base
interface Saved
class Order(val id: Int) : Base(), Saved {
    @GetMapping("/orders")
    fun orders() {}
}
"""


def test_extract_languages_without_executing_source():
    inputs = [('application/service.py', PYTHON), ('domain/loan.rs', RUST), ('infra/order.kt', KOTLIN)]
    results = [analyze_file(UploadedSource(path=path, content=content)) for path, content in inputs]
    assert [result.language for result in results] == ['Python', 'Rust', 'Kotlin']
    assert [{f.name for f in result.findings if f.kind == 'route'} for result in results] == [
        {'GET /loans/{id}'}, {'GET /loans', 'POST /loans'}, {'GET /orders'},
    ]
    for result, name, references, members in zip(results, ('SqlRepository', 'Loan', 'Order'),
                                                  (['Repository'], ['Persist'], ['Base', 'Saved']),
                                                  (['table'], ['id'], ['id'])):
        finding = next(f for f in result.findings if f.name == name)
        assert finding.references == references
        assert finding.members == members
        assert finding.line > 0
    assert analyze_file(UploadedSource(path='invalid.py', content='def :')).diagnostics
    with pytest.raises(ValidationError):
        UploadedSource(path='../file.py', content='')


def design_sample():
    return Document.model_validate({
        'proposal': {'title': '設備予約'},
        'classes': [
            {'id': 'c_loan', 'name': '貸出', 'attributes': ['状態:enum(貸出中|返却済)=貸出中'],
             'layer': 'domain', 'role': 'entity'},
        ],
        'endpoints': [{
            'id': 'api_return', 'method': 'POST', 'path': '/api/loans/{id}/return',
            'entity_id': 'c_loan',
            'transition': {'field': '状態', 'from_value': '貸出中', 'to_value': '返却済'},
        }],
        'hardware': {
            'devices': [
                {'id': 'hw_pc', 'name': '端末 <A>', 'kind': 'client'},
                {'id': 'hw_srv', 'name': 'サーバー', 'kind': 'server', 'requirements': '8 GB RAM'},
            ],
            'connections': [{'source': 'hw_pc', 'target': 'hw_srv', 'interface': 'HTTPS/TCP 443', 'bidirectional': True}],
        },
        'timing': [{'name': 'READY', 'points': [{'time_ms': 0, 'value': 'LOW'}, {'time_ms': 20, 'value': 'HIGH'}]}],
        'usecase_items': [{
            'id': 'uc_login', 'name': 'ログイン', 'actor': '顧客',
            'workflow': [
                {'id': 'step_ask', 'label': '要求', 'lane': 'customer', 'next_id': 'step_reply'},
                {'id': 'step_reply', 'label': '応答', 'lane': 'system', 'kind': 'end'},
            ],
        }],
        'source_draft': 'レビュー済みの人間による追記',
    })


def test_design_api_persists_and_zips_all_views(tmp_path):
    db = tmp_path / 'workspace.db'
    store = Store(db)
    store.create('facility')
    editor = {'Authorization': 'Bearer ' + store.invite('facility', '設計者', 'editor')}
    viewer = {'Authorization': 'Bearer ' + store.invite('facility', '読者', 'viewer')}
    client = TestClient(create_app(db))
    base = '/api/compute/projects/facility'
    data = {'files': [{'path': 'infra/storage.py', 'content': PYTHON}]}
    assert client.post(base + '/source-analysis', json=data).status_code == 401
    assert client.post(base + '/source-analysis', json=data, headers=viewer).status_code == 403
    observations = client.post(base + '/source-analysis', json=data, headers=editor).json()
    document = design_sample().model_dump()
    document['source_files'] = observations
    assert client.post(base + '/design', json=document, headers=viewer).status_code == 403
    response = client.post(base + '/design', json=document, headers=editor)
    assert response.status_code == 200
    payload = response.json()
    diagrams = {item['id']: item['svg'] for item in payload['diagrams']}
    for svg in diagrams.values():
        ElementTree.fromstring(svg)
    assert '貸出中' in diagrams['state'] and '返却済' in diagrams['state']
    assert '端末 &lt;A&gt;' in diagrams['hardware'] and 'HTTPS/TCP 443' in diagrams['hardware']
    assert 'SqlRepository' in diagrams['layers'] and 'stroke-dasharray' in diagrams['layers']
    assert 'READY' in diagrams['timing'] and '20' in diagrams['timing']
    assert '顧客' in diagrams['sequence-uc_login'] and '応答' in diagrams['sequence-uc_login']
    assert 'infra/storage.py:7' in payload['draft']
    doc_url = '/api/knowledge/projects/facility'
    saved = client.put(doc_url, json={'version': 1, 'document': document}, headers=editor)
    assert saved.status_code == 200
    older = {key: value for key, value in document.items() if key not in {'hardware', 'timing', 'source_files', 'source_draft'}}
    older['classes'] = [{key: value for key, value in doc.items() if key not in {'layer', 'role', 'source_ref'}}
                        for doc in document['classes']]
    assert client.put(doc_url, json={'version': 2, 'document': older}, headers=editor).status_code == 200
    saved_design = client.get(base + '/design', headers=viewer).json()
    assert saved_design == {**payload, 'version': 3}
    generated = client.post(doc_url + '/builds', headers=editor, json={'version': 3}).json()
    result = client.get(doc_url + '/builds/3/zip', headers=viewer)
    assert result.status_code == 200
    with ZipFile(BytesIO(result.content)) as archive:
        assert archive.testzip() is None
        root = generated['filename'].removesuffix('.zip')
        assert archive.read(root + '/design/timing.svg').decode() == diagrams['timing']
        assert archive.read(root + '/design/source-proposal.md').decode() == payload['draft']
        assert archive.read(root + '/design/source-proposal-edited.md').decode() == document['source_draft']


def test_invalid_graph_and_timing_are_rejected():
    document = design_sample().model_dump()
    document['hardware']['connections'][0]['target'] = 'hw_missing'
    with pytest.raises(ValidationError, match='接続先'):
        Document.model_validate(document)
    document = design_sample().model_dump()
    document['timing'][0]['points'][1]['time_ms'] = 0
    with pytest.raises(ValidationError, match='昇順'):
        Document.model_validate(document)


def test_larger_source_observations_fit_in_saved_document(tmp_path):
    db = tmp_path / 'workspace.db'
    store = Store(db)
    store.create('facility')
    editor = {'Authorization': 'Bearer ' + store.invite('facility', '設計者', 'editor')}
    client = TestClient(create_app(db))
    document = design_sample().model_dump()
    document['source_draft'] = 'a' * 265_000
    base = '/api/knowledge/projects/facility'
    response = client.put(base, headers=editor, json={'version': 1, 'document': document})
    assert response.status_code == 200
    assert client.get(base, headers=editor).json()['document']['source_draft'] == document['source_draft']
    # The raw and XMI limits continue to apply.
    assert client.put(base, headers=editor, content=b'x' * 262_145).status_code == 413
