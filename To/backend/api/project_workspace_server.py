"""Isolated local preview, not the public sharing server."""
import argparse, logging, re
from dataclasses import asdict
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, Query, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .services.tools.project_collaboration.store import Store
from .services.tools.project_collaboration.model import Document, export_xmi
from .services.tools.project_collaboration.xmi_importer import import_xmi
from .services.tools.project_collaboration.traceability import review
from .services.tools.project_generation.proposal_build import BUILD_GENERATION, ProposalBuildError, build_proposal

from .services.tools.project_design.diagrams import render_design
from .services.tools.project_design.source_analysis import SourceBatch, analyze_file, draft_proposal
from .services.tools.project_generation.implementation import compile_implementation

logger = logging.getLogger(__name__)


def design_payload(document):
    return {
        'diagrams': [asdict(diagram) for diagram in render_design(document, compile_implementation(document))],
        'draft': draft_proposal(document.source_files, document.proposal.title),
    }

ASSETS=Path(__file__).parent/'share_assets/project'
MAX_UPLOAD_BYTES = 262_144
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
class Edit(BaseModel):
    version: int = Field(ge=1,le=2147483647)
    document: Document

class BuildProject(BaseModel):
    version: int = Field(ge=1, le=2147483648)


class NewProject(BaseModel):
    pid: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
    title: str = Field(min_length=1, max_length=120)
    editor_name: str = Field(min_length=1, max_length=80)


def create_app(db, *, allow_create=False):
    store=Store(db)
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    app.mount('/designs', StaticFiles(directory=ASSETS / 'diagrams'), name='design-assets')
    @app.middleware('http')
    async def guard(request: Request, call_next):
        if request.method in ('PUT','POST'):
            # Versioned JSON documents can include many source observations. Keep the smaller
            # upload limit for XMI, source batches and the other existing endpoints.
            is_json = request.headers.get('content-type', '').split(';', 1)[0].strip().lower() == 'application/json'
            document_request = request.method == 'PUT' or request.url.path.endswith('/design')
            limit = MAX_DOCUMENT_BYTES if is_json and document_request else MAX_UPLOAD_BYTES
            try:
                size = int(request.headers.get('content-length', '-1'))
            except ValueError:
                size = -1
            if not 0 <= size <= limit:
                return JSONResponse({'detail': 'リクエストのサイズ上限を超えています。'}, status_code=413)
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > limit:
                    return JSONResponse({'detail': 'リクエストのサイズ上限を超えています。'}, status_code=413)
                body.extend(chunk)
            request._body = bytes(body)
        response=await call_next(request)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; script-src 'self'; img-src blob:; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})
        return response
    def member(pid,authorization,write=False):
        if not re.fullmatch(r'Bearer [A-Za-z0-9_-]{43}',authorization or ''): raise HTTPException(401,'認証が必要です')
        m=store.member(pid,authorization[7:])
        if not m or (write and m['role']!='editor'): raise HTTPException(403,'権限がありません')
        return m
    @app.get('/')
    def index(): return FileResponse(ASSETS/'index.html')
    @app.get('/workspace.js')
    def js(): return FileResponse(ASSETS/'workspace.js',media_type='application/javascript')
    @app.get('/traceability.js')
    def trace_js(): return FileResponse(ASSETS/'traceability.js',media_type='application/javascript')
    @app.get('/workspace.css')
    def css(): return FileResponse(ASSETS/'workspace.css',media_type='text/css')
    @app.get('/api/project_api.js')
    def project_api_js():
        return FileResponse(ASSETS / 'api/project_api.js', media_type='application/javascript')

    @app.get('/editors/proposal_editor.js')
    def proposal_editor_js():
        return FileResponse(ASSETS / 'editors/proposal_editor.js', media_type='application/javascript')

    @app.get('/workflow.js')
    def workflow_js():
        return FileResponse(ASSETS / 'project_workflow.js', media_type='application/javascript')

    @app.get('/editors/workflow_editor.js')
    def workflow_editor_js():
        return FileResponse(ASSETS / 'editors/workflow_editor.js', media_type='application/javascript')

    @app.get('/api/project-workspace/settings')
    def settings():
        return {'allow_create': allow_create, 'build_generation': BUILD_GENERATION}

    if allow_create:
        @app.post('/api/knowledge/projects', status_code=201)
        def create(data: NewProject):
            title = data.title.strip()
            editor_name = data.editor_name.strip()
            if not title or not editor_name:
                raise HTTPException(422, '企画名と編集者名を入力してください')
            project = store.create_with_editor(data.pid, title, editor_name)
            if project is None:
                raise HTTPException(409, 'このプロジェクトIDは既に使われています')
            return project

    @app.get('/api/knowledge/projects/{pid}')
    def read(pid:str,authorization:str=Header(default='')):
        m=member(pid,authorization); return {**store.read(pid),'role':m['role']}
    @app.put('/api/knowledge/projects/{pid}')
    def save(pid:str,edit:Edit,authorization:str=Header(default='')):
        m=member(pid,authorization,True)
        if not store.save(pid,edit.version,edit.document,m['name']): raise HTTPException(409,'競合: 編集内容を退避して最新版を取得してください')
        return {'version':edit.version+1}
    @app.get('/api/knowledge/projects/{pid}/builds')
    def builds(pid: str, authorization: str = Header(default='')):
        member(pid, authorization)
        return store.builds(pid)

    @app.post('/api/knowledge/projects/{pid}/builds')
    def generate(pid: str, request: BuildProject, authorization: str = Header(default='')):
        member(pid, authorization, True)
        saved = store.read(pid)
        if saved['version'] != request.version:
            raise HTTPException(409, '企画書が更新されています。最新版を取得してください。')
        existing = store.build(pid, request.version, generation=BUILD_GENERATION)
        if existing:
            return existing
        document = Document.model_validate(saved['document'])
        try:
            artifact = build_proposal(pid, request.version, document)
        except ProposalBuildError as error:
            raise HTTPException(502, str(error)) from error
        except OSError as error:
            logger.exception('Could not stage a workspace project build')
            raise HTTPException(503, '生成結果を保存できませんでした。時間をおいてもう一度お試しください。') from error
        return store.save_build(
            pid, request.version, BUILD_GENERATION, artifact.filename, artifact.file_count,
            artifact.api_count, artifact.issues, artifact.content,
        )

    @app.get('/api/knowledge/projects/{pid}/builds/{version}/zip')
    def download_build(
        pid: str, version: int, authorization: str = Header(default=''),
        generation: int | None = Query(default=None, ge=1, le=2147483647),
    ):
        member(pid, authorization)
        if not 1 <= version <= 2147483648:
            raise HTTPException(404, '指定された版の生成結果はありません')
        artifact = store.build(pid, version, generation=generation, include_zip=True)
        if artifact is None:
            raise HTTPException(404, '指定された版の生成結果はありません')
        return Response(
            artifact['content'], media_type='application/zip',
            headers={'Content-Disposition': f'attachment; filename="{artifact["filename"]}"'},
        )

    @app.post('/api/compute/projects/{pid}/source-analysis')
    def analyze_sources(pid: str, batch: SourceBatch, authorization: str = Header(default='')):
        member(pid, authorization, True)
        if len({file.path for file in batch.files}) != len(batch.files):
            raise HTTPException(422, '同じ相対パスのファイルが複数あります')
        return [analyze_file(file) for file in batch.files]

    @app.get('/api/compute/projects/{pid}/design')
    def saved_design(pid: str, authorization: str = Header(default='')):
        member(pid, authorization)
        saved = store.read(pid)
        return {**design_payload(Document.model_validate(saved['document'])), 'version': saved['version']}

    @app.post('/api/compute/projects/{pid}/design')
    def draft_design(pid: str, document: Document, authorization: str = Header(default='')):
        member(pid, authorization, True)
        return design_payload(document)

    @app.post('/api/compute/projects/{pid}/review')
    def review_draft(pid:str, document:Document, authorization:str=Header(default='')):
        member(pid,authorization,True)
        return review(document)
    @app.get('/api/compute/projects/{pid}/review')
    def review_saved(pid:str, authorization:str=Header(default='')):
        member(pid,authorization)
        data=store.read(pid)
        return {**review(Document.model_validate(data['document'])),'version':data['version']}
    @app.get('/api/knowledge/projects/{pid}/history')
    def history(pid:str,authorization:str=Header(default='')):
        member(pid,authorization); return store.history(pid)
    @app.get('/api/knowledge/projects/{pid}/history/{version}')
    def revision(pid: str, version: int, authorization: str = Header(default='')):
        member(pid, authorization)
        if not 1 <= version <= 2147483647:
            raise HTTPException(404, 'このバージョンの保存履歴はありません')
        data = store.revision(pid, version)
        if data is None:
            raise HTTPException(404, 'このバージョンの保存履歴はありません')
        return data

    @app.get('/api/media_io/projects/{pid}/xmi')
    def xmi(pid:str,authorization:str=Header(default='')):
        member(pid,authorization); return Response(export_xmi(Document.model_validate(store.read(pid)['document'])),media_type='application/xml',headers={'Content-Disposition':'attachment; filename="project.xmi"'})
    @app.post('/api/media_io/projects/{pid}/xmi/preview')
    async def xmi_preview(pid: str, request: Request, authorization: str=Header(default='')):
        member(pid,authorization,True)
        try:
            document=import_xmi(await request.body())
        except ValueError as exc:
            raise HTTPException(422, 'XMI import rejected: '+str(exc)[:300]) from exc
        return {'classes': [c.model_dump() for c in document.classes],
                'relationships': [r.model_dump() for r in document.relationships],
                'warning': 'Only class names, untyped attributes and binary associations; layout regenerated.'}
    return app

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', default='project_workspace.db')
    commands = parser.add_subparsers(dest='cmd', required=True)

    create = commands.add_parser('create')
    create.add_argument('pid')
    invite = commands.add_parser('invite')
    invite.add_argument('pid')
    invite.add_argument('name')
    invite.add_argument('role', choices=['editor', 'viewer'])
    serve = commands.add_parser('serve')
    serve.add_argument('--host', default='127.0.0.1')
    serve.add_argument('--port', type=int, default=8768)
    serve.add_argument('--allow-create', action='store_true',
                       help='Enable browser creation in a private environment')
    args = parser.parse_args()
    if args.cmd == 'serve':
        import uvicorn

        uvicorn.run(create_app(args.db, allow_create=args.allow_create),
                    host=args.host, port=args.port)
        return
    store = Store(args.db)
    if args.cmd == 'create':
        store.create(args.pid)
    else:
        print(store.invite(args.pid, args.name, args.role))


if __name__ == '__main__':
    main()
