import pytest
from fastapi import APIRouter, FastAPI, Depends
from api.routers.media_io_wiring import build_media_io_router
from api.services.manager.KnowledgeRoutesManager import KnowledgeRoutesManager


def make(prefix):
    r = APIRouter(prefix=prefix)
    def guard(): pass
    @r.get('/test', dependencies=[Depends(guard)])
    def endpoint(): return {'ok': True}
    return r


def test_preserve_urls_order_dependencies():
    poster, raspi, download = [make('/api/'+x) for x in ('poster','raspi','projects')]
    before, after = FastAPI(), FastAPI()
    for r in (poster, raspi, download): before.include_router(r)
    after.include_router(build_media_io_router(poster=poster, raspi=raspi, project_download=download))
    assert before.openapi() == after.openapi()
    assert [(r.path,len(r.dependant.dependencies)) for r in before.routes if hasattr(r,'dependant')] == [(r.path,len(r.dependant.dependencies)) for r in after.routes if hasattr(r,'dependant')]


def test_share_requires_review():
    p,d,s = [make('/api/'+x) for x in ('poster','projects','share')]
    with pytest.raises(ValueError): build_media_io_router(poster=p,project_download=d,share=s)
    hub = build_media_io_router(poster=p,project_download=d,share=s,share_reviewed=True)
    assert '/api/share/test' in [r.path for r in hub.routes]


def test_duplicate_empty_local_only():
    p=make('/api/poster')
    for d in (p,make('/api/poster'),APIRouter()):
        with pytest.raises(ValueError): build_media_io_router(poster=p,project_download=d)
    d=APIRouter()
    @d.post('/api/system/tests/run')
    def run(): pass
    with pytest.raises(ValueError): build_media_io_router(poster=p,project_download=d)
