"""Standalone FastAPI entry point. The server never stores uploaded source or drafts."""
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.staticfiles import StaticFiles

from .interchange import (
    MAX_ANALYSIS, MAX_ENTRY, MAX_UPLOAD, PackageError, Workbook, analysis_markdown,
    design_diagrams, export_archive, open_package, proposal_bytes, proposal_markdown, planning_markdown,
)
from .planning import planning_config
from .source_analysis import LANGUAGES, SourceBatch, analyze_file

ASSETS = Path(__file__).with_name('static')
FORMATS = {
    'proposal.json': ('application/json', proposal_bytes),
    'PROPOSAL.md': ('text/markdown', proposal_markdown),
    'SOURCE_ANALYSIS.md': ('text/markdown', analysis_markdown),
    'PLANNING.md': ('text/markdown', planning_markdown),
    'proposal-review.zip': ('application/zip', export_archive),
}


def create_app():
    app = FastAPI(title='企画書スタジオ', docs_url=None, redoc_url=None, openapi_url=None)
    app.mount('/static', StaticFiles(directory=ASSETS), name='static')

    @app.middleware('http')
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.update({
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer',
            'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; "
                                       "connect-src 'self'; img-src blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        })
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        # Never reflect a submitted source file or proposal into a validation response.
        first = error.errors()[0]
        location = ' / '.join(str(part) for part in first['loc'] if part != 'body')
        return JSONResponse({'detail': f'入力を確認してください（{location}: {first["msg"]}）。'}, status_code=422)

    async def read_body(request, limit):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > limit:
                raise HTTPException(413, '選択したデータが読み込み上限を超えています。')
            data.extend(chunk)
        return bytes(data)

    def validate_input(model, raw):
        from pydantic import ValidationError

        try:
            return model.model_validate_json(raw)
        except ValidationError as error:
            raise RequestValidationError(error.errors(include_input=False)) from error

    @app.get('/')
    def index():
        return FileResponse(ASSETS / 'index.html')

    @app.get('/api/config')
    def config():
        return {'languages': LANGUAGES, 'workbook': Workbook(), 'file_limit': 65_536,
                'source_batch_limit': 16, 'analysis_limit': MAX_ANALYSIS, 'upload_limit': MAX_UPLOAD,
                'planning': planning_config()}

    @app.post('/api/analyze')
    async def analyze(request: Request):
        batch = validate_input(SourceBatch, await read_body(request, 262_144))
        if len({item.path for item in batch.files}) != len(batch.files):
            raise HTTPException(422, '同じ相対パスのソースファイルが複数あります。')
        return await run_in_threadpool(lambda: [analyze_file(item) for item in batch.files])

    @app.post('/api/open')
    async def read_proposal(request: Request):
        content_type = request.headers.get('content-type', '').split(';', 1)[0]
        if content_type not in {'application/zip', 'application/json'}:
            raise HTTPException(415, '企画書のZIPかJSONを選択してください。')
        is_zip = content_type == 'application/zip'
        raw = await read_body(request, MAX_UPLOAD if is_zip else MAX_ENTRY)
        try:
            return await run_in_threadpool(open_package, raw, is_zip)
        except PackageError as error:
            raise HTTPException(422, str(error)) from error

    @app.post('/api/design')
    async def draw_design(request: Request):
        book = validate_input(Workbook, await read_body(request, MAX_UPLOAD))
        return await run_in_threadpool(lambda: [asdict(diagram) for diagram in design_diagrams(book)])

    @app.post('/api/export/{name}')
    async def export(request: Request, name: str):
        if name not in FORMATS:
            raise HTTPException(404, '出力形式が見つかりません。')
        book = validate_input(Workbook, await read_body(request, MAX_UPLOAD))
        media_type, writer = FORMATS[name]
        try:
            result = await run_in_threadpool(writer, book)
        except PackageError as error:
            raise HTTPException(422, str(error)) from error
        return Response(result, media_type=media_type, headers={'Content-Disposition': f'attachment; filename="{name}"'})

    return app


app = create_app()
