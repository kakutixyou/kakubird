from fastapi import FastAPI, APIRouter
from pydantic import BaseModel
from api.services.manager.KnowledgeRoutesManager import KnowledgeRoutesManager


def test_scan_without_import(tmp_path):
    (tmp_path/'routes_poster.py').write_text('''from fastapi import APIRouter\nraise RuntimeError("must not run")\nrouter=APIRouter(prefix="/api/poster")\n@router.post("/generate")\ndef generate(text: str): pass\n''')
    sub=tmp_path/'knowledge'; sub.mkdir()
    (sub/'memory.py').write_text('router=APIRouter(prefix="/api/to")\n@router.delete("/memory/all")\ndef clear(): pass\n')
    (tmp_path/'bad.py').write_text('def :')
    result=KnowledgeRoutesManager(tmp_path).scan()
    assert len(result['declarations'])==2
    assert {x['declared_path'] for x in result['declarations']}=={'/api/poster/generate','/api/to/memory/all'}
    assert result['warnings'][0]['reason']=='SyntaxError'


def test_dynamic_and_aggregate(tmp_path):
    (tmp_path/'routes_chat.py').write_text('router=APIRouter(prefix=PREFIX)\n@router.post("/chat")\ndef chat(): pass\nrouter.include_router(other)\n')
    result=KnowledgeRoutesManager(tmp_path).scan()
    assert result['declarations'][0]['declared_path'] is None
    assert {w['reason'] for w in result['warnings']}=={'dynamic_path','dynamic_or_composed_route'}


def test_registered_contract_and_candidates():
    class Body(BaseModel):
        text: str
    app=FastAPI(); router=APIRouter(prefix='/poster',tags=['Word Poster'])
    @router.post('/generate')
    def generate(body: Body):
        raise AssertionError('must not execute')
    @router.post('/hidden',include_in_schema=False)
    def hidden(): pass
    app.include_router(router,prefix='/api')
    app.openapi() # stale cache must not hide new routes
    @app.get('/new')
    def new(): pass
    inventory=KnowledgeRoutesManager().registered(app)
    assert len(inventory['operations'])==3
    matches=KnowledgeRoutesManager.candidates(inventory,query='poster',method='POST',media_type='application/json')
    assert len(matches)==1 and matches[0]['path']=='/api/poster/generate'
    assert matches[0]['execution_allowed'] is False
    assert 'Body' in inventory['components']['schemas']
    assert not KnowledgeRoutesManager.candidates(inventory,query='hidden')


def test_duplicate_excluded():
    app=FastAPI()
    @app.get('/x/{a}')
    def first(a: str): pass
    @app.get('/x/{b}')
    def second(b: str): pass
    inv=KnowledgeRoutesManager().registered(app)
    assert all(r['ambiguous'] for r in inv['operations'])
    assert KnowledgeRoutesManager.candidates(inv)==[]


def test_json_body_type_matching():
    class TextBody(BaseModel):
        text: str
    class NumberBody(BaseModel):
        number: int
    app=FastAPI()
    @app.post('/text')
    def text(body: TextBody): pass
    @app.post('/number')
    def number(body: NumberBody): pass
    inv=KnowledgeRoutesManager().registered(app)
    match=KnowledgeRoutesManager.json_body_candidates
    assert [x['path'] for x in match(inv, {'text':'hello'})]==['/text']
    assert [x['path'] for x in match(inv, {'number':3})]==['/number']
    assert not match(inv, {'number':'3'})
    assert not match(inv, {})
    assert not match(inv, {'text':3})


def test_external_schema_reference_rejected():
    app=FastAPI()
    @app.post('/x')
    def x(body: dict): pass
    inv=KnowledgeRoutesManager().registered(app)
    inv['operations'][0]['contract']['requestBody']['content']['application/json']['schema']={'$ref':'https://example.invalid/schema'}
    assert not KnowledgeRoutesManager.json_body_candidates(inv, {})


def test_compare_declared_and_registered(tmp_path):
    (tmp_path/'routes_chat.py').write_text('router=APIRouter(prefix="/api/chat")\n@router.post("")\ndef chat(): pass\n')
    app=FastAPI()
    @app.get('/health')
    def health(): pass
    manager=KnowledgeRoutesManager(tmp_path)
    report=manager.compare_declared_and_registered(manager.scan(),manager.registered(app))
    assert report['declared_only']==[{'method':'POST','path':'/api/chat'}]
    assert report['registered_only']==[{'method':'GET','path':'/health'}]


def test_registration_group_and_capability():
    from api.services.manager.KnowledgeRoutesManager import domain_for, registration_domain_for
    assert registration_domain_for('routes_memory.py') == 'knowledge'
    assert domain_for('routes_memory.py','/api/to/values/evaluate') == 'compute'
    assert registration_domain_for('media_io/share.py') == 'media_io'
    assert domain_for('routes_share.py','/api/share/create') == 'media_io'
    assert registration_domain_for('external/scraper_bridge.py') == 'external'
    assert registration_domain_for('routes_vscode_code_linker.py') == 'system'


def test_factory_static_scan(tmp_path):
    (tmp_path/'routes_project_download.py').write_text('''def factory():
    project_router = APIRouter(prefix="/api/projects")
    @project_router.get("/download/{archive_name}")
    def download(archive_name: str): pass
    return project_router
router = factory()
''')
    row = KnowledgeRoutesManager(tmp_path).scan()['declarations'][0]
    assert row['declared_path'] == '/api/projects/download/{archive_name}'
    assert row['registration_domain'] == 'media_io'
    assert row['execution_allowed'] is False


def test_share_discovery_never_grants_execution():
    app = FastAPI()
    @app.post('/api/share/create')
    def create(): pass
    row = KnowledgeRoutesManager().registered(app)['operations'][0]
    assert 'share_boundary_review' in row['review_flags']
    assert row['execution_allowed'] is False
