from io import BytesIO
import json
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from studio.interchange import MAX_ENTRY, Workbook, open_package, proposal_bytes
from studio.server import create_app
from studio.to_compat.project_collaboration.model import Document

FIXTURES = [
    ('application/app.py', 'class Loan: pass\n@app.get("/items")\ndef read(): pass\nraise RuntimeError("never execute")',
     'Python', 'Loan', 'GET /items'),
    ('domain/lib.rs', 'struct Loan { id: i32 }\nfn setup() { Router::new().route("/items", get(find)); }',
     'Rust', 'Loan', 'GET /items'),
    ('application/App.kt', 'class Api {\n @GetMapping("/items")\n fun list() {}\n}',
     'Kotlin', 'Api', 'GET /items'),
    ('frontend/App.jsx', 'const Screen=()=> <div/>; app.get("/items", read);',
     'JavaScript', 'Screen', 'GET /items'),
    ('frontend/App.tsx', 'interface Loan{ id:string }\nfunction Screen(){ return <p/>; }\nrouter.post("/items", save);',
     'TypeScript', 'Loan', 'POST /items'),
    ('src/loan.go', 'package main\nimport "net/http"\ntype Loan struct{ ID int }\nfunc main(){http.HandleFunc("GET /items", list)}',
     'Go', 'Loan', 'GET /items'),
    ('src/Loan.java', 'class Loan { String id; @GetMapping("/items") void call() {} }',
     'Java', 'Loan', 'GET /items'),
    ('src/Loan.cs', 'class Loan { [HttpGet("/items")] public void Read() {} }',
     'C#', 'Loan', 'GET /items'),
    ('c/loan.c', '#include <stdio.h>\nstruct Loan{int count;}; int get(struct Loan *p){return p->count;}',
     'C', 'Loan', None),
    ('cpp/loan.hpp', '#include <vector>\nclass Loan:public Base {int count; void f(){} };',
     'C++', 'Loan', None),
]


@pytest.mark.parametrize('path,code,language,symbol,route', FIXTURES)
def test_language_declarations_and_routes(path, code, language, symbol, route):
    client = TestClient(create_app())
    response = client.post('/api/analyze', json={'files': [{'path': path, 'content': code}]})
    assert response.status_code == 200, response.text
    result = response.json()[0]
    assert result['language'] == language
    facts = {item['name']: item for item in result['findings']}
    assert facts[symbol]['line'] >= 1
    if route:
        assert facts[route]['kind'] == 'route'
    if language == 'JavaScript':
        assert facts[symbol]['role'] == 'boundary'
    if language == 'C++':
        assert facts[symbol]['references'] == ['Base']
    if language == 'Go':
        assert facts[symbol]['members'] == ['ID']


def test_zip_roundtrip_and_to_compatible_output():
    client = TestClient(create_app())
    book = client.get('/api/config').json()['workbook']
    book['source_version'] = 8
    book['document']['proposal']['title'] = '設備の運用'
    book['document']['hardware']['devices'] = [{'id': 'hw_test', 'kind': 'sensor', 'name': '温度計'}]
    facts = client.post('/api/analyze', json={'files': [{'path': 'main.go', 'content': 'package test\ntype Loan struct { ID int }\n'}]}).json()
    book['analysis'] = facts
    book['planning']['theme'] = 'iot'
    book['planning']['failures'] = '通信断の間は端末に測定値を保持する'
    output = client.post('/api/export/proposal-review.zip', json=book)
    assert output.status_code == 200, output.text
    with ZipFile(BytesIO(output.content)) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) >= {
            'proposal.json', 'analysis.json', 'planning.json', 'PROPOSAL.md', 'SOURCE_ANALYSIS.md', 'PLANNING.md',
        }
        snapshot = json.loads(archive.read('proposal.json'))
        assert Document.model_validate(snapshot['document']).hardware.devices[0].name == '温度計'
        assert 'Go' in archive.read('analysis.json').decode()
        assert '要確認' in archive.read('PLANNING.md').decode()
        assert book['planning']['failures'] in archive.read('PROPOSAL.md').decode()
        assert 'Loan' in archive.read('design/layers.svg').decode()
    reopened = client.post('/api/open', content=output.content, headers={'Content-Type': 'application/zip'})
    assert reopened.json()['analysis'] == facts
    assert reopened.json()['planning'] == book['planning']
    assert reopened.json()['source_version'] == 8


def test_reads_nested_to_snapshot_only():
    workbook = Workbook(source_version=14)
    workbook.document.proposal.title = '顧客ポータル'
    zip_data = BytesIO()
    with ZipFile(zip_data, 'w') as archive:
        archive.writestr('generated-app/proposal.json', proposal_bytes(workbook))
        archive.writestr('generated-app/app.py', 'raise RuntimeError("never execute")')
    opened = open_package(zip_data.getvalue(), True)
    assert opened.document.proposal.title == '顧客ポータル'
    assert opened.source_version == 14


@pytest.mark.parametrize('entries', [
    {'x/../proposal.json': b'{}'},
    {'one/proposal.json': b'{}', 'two/proposal.json': b'{}'},
    {'proposal.json': b'x' * (MAX_ENTRY + 1)},
])
def test_invalid_archive_entries_return_422(entries):
    client = TestClient(create_app())
    payload = BytesIO()
    with ZipFile(payload, 'w') as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    result = client.post('/api/open', content=payload.getvalue(), headers={'Content-Type': 'application/zip'})
    assert result.status_code == 422


def test_invalid_input_does_not_reflect_source_body():
    client = TestClient(create_app())
    response = client.post('/api/analyze', json={'files': [{'path': '../bad.py', 'content': 'raw-sensitive-content'}]})
    assert response.status_code == 422
    assert 'raw-sensitive-content' not in response.text


def test_next_dynamic_segment_and_go_methodless_route():
    client = TestClient(create_app())
    reports = client.post('/api/analyze', json={'files': [
        {'path': 'src/app/(internal)/items/[itemId]/route.ts', 'content': 'export function GET() {}'},
        {'path': 'server.go', 'content': 'package main\nfunc main(){http.HandleFunc("/health", serve)}\n'},
    ]}).json()
    assert reports[0]['findings'][0]['name'] == 'GET /items/{itemId}'
    assert reports[1]['findings'][0]['name'] == 'ANY /health'


def test_security_operations_include_review_questions():
    client = TestClient(create_app())
    book = client.get('/api/config').json()['workbook']
    book['planning']['theme'] = 'security'
    book['planning']['assets'] = '顧客の連絡先'
    book['planning']['responsibility'] = '監視担当が検知し、管理者が復旧を承認する'
    result = client.post('/api/export/PLANNING.md', json=book)
    assert result.status_code == 200
    assert '顧客の連絡先' in result.text
    assert '管理者が復旧を承認する' in result.text
    assert '検知・記録・監査' in result.text
    assert '要確認' in result.text
