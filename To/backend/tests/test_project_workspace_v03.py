import pytest
from pydantic import ValidationError
from api.services.tools.project_collaboration.model import Document
from api.services.tools.project_collaboration.traceability import review
from test_project_workspace_v02 import setup


def sample():
    return Document(usecase_items=[dict(id='uc_a',name='記録',actor='利用者',flow='保存する',exception='再試行')],classes=[dict(id='c_a',name='Record')],screens=[dict(id='scr_a',name='記録画面',action='保存')],endpoints=[dict(id='api_a',method='POST',path='/records')],traces=[dict(usecase_id='uc_a',target_type=k,target_id=v) for k,v in [('class','c_a'),('screen','scr_a'),('api','api_a')]])


def test_complete():
    assert review(sample()) == dict(issues=[],usecase_count=1,linked_pairs=3,possible_pairs=3)


def test_deleted_reference():
    d=sample(); d.classes=[]
    result=review(d)
    assert {i['code'] for i in result['issues']} == {'dangling_reference','missing_class'}
    assert result['linked_pairs']==2


def test_empty_and_missing():
    assert review(Document())['issues'][0]['code']=='no_usecases'
    d=Document(usecase_items=[dict(id='uc_x',name='UC',actor='A')])
    assert {i['code'] for i in review(d)['issues']} == {'missing_screen','missing_class','missing_api','missing_flow','missing_exception'}

@pytest.mark.parametrize('key',['screens','endpoints','traces'])
def test_duplicates(key):
    d=sample().model_dump(); d[key]*=2
    with pytest.raises(ValidationError): Document.model_validate(d)


def test_endpoint_is_design_only():
    d=sample().model_dump(); d['endpoints'][0]['path']='https://example.com'
    with pytest.raises(ValidationError): Document.model_validate(d)


def test_api_review_permissions_no_write(setup):
    c,h=setup; url='/api/compute/projects/demo/review'; data=sample().model_dump()
    assert c.post(url,json=data).status_code==401
    assert c.post(url,json=data,headers=h['viewer']).status_code==403
    assert c.get(url.replace('demo','other'),headers=h['editor']).status_code==403
    assert c.post(url.replace('demo','other'),json=data,headers=h['editor']).status_code==403
    assert c.post(url,json=data,headers=h['editor']).json()['linked_pairs']==3
    assert c.get(url,headers=h['viewer']).json()['linked_pairs']==0
    base='/api/knowledge/projects/demo'
    assert c.get(base,headers=h['editor']).json()['version']==1
    assert c.put(base,json={'version':1,'document':data},headers=h['editor']).status_code==200
    r=c.get(url,headers=h['viewer']).json(); assert r['linked_pairs']==3 and r['version']==2
    assert c.put(base,json={'version':1,'document':data},headers=h['editor']).status_code==409
    assert c.get(base,headers=h['viewer']).json()['document']==data
    assert c.get('/traceability.js').status_code==200
