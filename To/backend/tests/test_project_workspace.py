from fastapi.testclient import TestClient
from api.project_workspace_server import create_app
from api.services.tools.project_collaboration.store import Store
from xml.etree import ElementTree as ET

def test_collaboration(tmp_path):
    db=tmp_path/'test.db'; s=Store(db); s.create('demo'); s.create('other')
    a=s.invite('demo','A','editor'); b=s.invite('demo','B','editor'); v=s.invite('demo','V','viewer')
    def h(t): return {'Authorization':'Bearer '+t}
    c=TestClient(create_app(db)); url='/api/knowledge/projects/demo'
    assert c.get(url).status_code==401
    assert c.get('/api/knowledge/projects/other',headers=h(a)).status_code==403
    data=c.get(url,headers=h(a)).json(); assert data['version']==1
    doc=data['document']; doc['classes']=[{'id':'c_a','name':'User'},{'id':'c_b','name':'Camera'}]; doc['relationships']=[{'source':'c_a','target':'c_b'}]
    edit={'version':1,'document':doc}
    assert c.put(url,headers=h(v),json=edit).status_code==403
    assert c.put(url,headers=h(a),json=edit).status_code==200
    assert c.put(url,headers=h(b),json=edit).status_code==409
    assert c.get(url,headers=h(b)).json()['version']==2
    assert c.get(url+'/history',headers=h(b)).json()[0]['actor']=='A'
    xml=c.get('/api/media_io/projects/demo/xmi',headers=h(v)); assert xml.status_code==200
    assert len(ET.fromstring(xml.content).findall('.//packagedElement'))==3
    edit['version']=2;doc['relationships'][0]['target']='missing'
    assert c.put(url,headers=h(a),json=edit).status_code==422
    assert c.get('/').status_code==200
    assert c.put(url,headers=h(a),content=b'x'*262145).status_code==413
