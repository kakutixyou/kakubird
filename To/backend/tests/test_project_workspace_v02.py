from fastapi.testclient import TestClient
from api.project_workspace_server import create_app
from api.services.tools.project_collaboration.store import Store
from api.services.tools.project_collaboration.model import Document, export_xmi
from api.services.tools.project_collaboration.xmi_importer import import_xmi
import pytest

@pytest.fixture
def setup(tmp_path):
    db=tmp_path/'p.db'; s=Store(db); s.create('demo'); s.create('other')
    return TestClient(create_app(db)), {r:{'Authorization':'Bearer '+s.invite('demo',r,r)} for r in ('editor','viewer')}

def sample():
    return Document(classes=[{'id':'c_a','name':'利用者','attributes':['名前']},{'id':'c_b','name':'縄跳び'}],relationships=[{'source':'c_a','target':'c_b'}])

def test_roundtrip():
    result=import_xmi(export_xmi(sample()))
    assert [c.name for c in result.classes]==['利用者','縄跳び']
    assert result.classes[0].attributes==['名前']
    assert result.relationships[0].source==result.classes[0].id
    assert result.relationships[0].target==result.classes[1].id

@pytest.mark.parametrize('raw',[b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]><x>&a;</x>',b'<broken>',b'<x/>',export_xmi(sample()).replace(b'uml:Class',b'uml:Component'),export_xmi(sample()).replace(b'name="ToProject"',b'name="ToProject" unexpected="1"')])
def test_reject(raw):
    with pytest.raises(ValueError): import_xmi(raw)

def test_preview_permissions_and_no_write(setup):
    c,h=setup; url='/api/media_io/projects/demo/xmi/preview'; raw=export_xmi(sample())
    assert c.post(url,content=raw).status_code==401
    assert c.post(url,content=raw,headers=h['viewer']).status_code==403
    assert c.post(url.replace('demo','other'),content=raw,headers=h['editor']).status_code==403
    assert c.post(url,content=b'x'*262145,headers=h['editor']).status_code==413
    assert c.post(url,content=b'<x/>',headers=h['editor']).status_code==422
    assert c.post(url,content=raw,headers=h['editor']).status_code==200
    assert c.get('/api/knowledge/projects/demo',headers=h['editor']).json()['version']==1

def test_uc_save(setup):
    c,h=setup; url='/api/knowledge/projects/demo'; data=c.get(url,headers=h['editor']).json(); doc=data['document']; assert doc['usecase_items']==[]
    doc['usecase_items']=[dict(id='uc_a',name='記録',actor='利用者',flow='保存する')]
    assert c.put(url,headers=h['editor'],json={'version':1,'document':doc}).status_code==200
    assert c.get(url,headers=h['viewer']).json()['document']['usecase_items'][0]['flow']=='保存する'
    doc['usecase_items']*=2
    assert c.put(url,headers=h['editor'],json={'version':2,'document':doc}).status_code==422
