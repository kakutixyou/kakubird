"""バウンダリ。画面を配信し、企画書に対応するAPIを登録する。

元の企画書と保存版は proposal.json、生成された画面・項目・APIの対応は
implementation.json にある。入力検証と状態遷移の実装は business.py を参照。
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from business import install_business_routes

ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / 'progress.db'
# 企画書の保存版を固定し、画面とAPIが同じ仕様を参照する。
PLAN = json.loads((ROOT / 'proposal.json').read_text(encoding='utf-8'))
IMPLEMENTATION = json.loads((ROOT / 'implementation.json').read_text(encoding='utf-8'))
USECASE_IDS = {item['id'] for item in PLAN['document']['usecase_items']}
app = FastAPI(title=PLAN['document']['proposal']['title'] or 'Project prototype', docs_url=None,
              redoc_url=None, openapi_url=None)


class Completion(BaseModel):
    done: bool


def progress_db():
    connection = sqlite3.connect(DATABASE)
    try:
        connection.execute('CREATE TABLE IF NOT EXISTS progress (id TEXT PRIMARY KEY, done INTEGER NOT NULL)')
    except BaseException:
        connection.close()
        raise
    return connection


@app.middleware('http')
async def headers(request, call_next):
    response = await call_next(request)
    response.headers.update({
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
    })
    return response


@app.get('/')
def index():
    return FileResponse(ROOT / 'index.html')


@app.get('/style.css')
def stylesheet():
    return FileResponse(ROOT / 'style.css', media_type='text/css')


@app.get('/script.js')
def script():
    return FileResponse(ROOT / 'script.js', media_type='application/javascript')


@app.get('/business.js')
def business_script():
    return FileResponse(ROOT / 'business.js', media_type='application/javascript')


@app.get('/workflow.js')
def workflow_script():
    return FileResponse(ROOT / 'workflow.js', media_type='application/javascript')


@app.get('/api/plan')
def read_plan():
    with closing(progress_db()) as connection:
        completed = [row[0] for row in connection.execute('SELECT id FROM progress WHERE done = 1')]
    return {**PLAN, 'completed': completed, 'implementation': IMPLEMENTATION}


@app.put('/api/use-cases/{usecase_id}/completion')
def update_completion(usecase_id: str, value: Completion):
    if usecase_id not in USECASE_IDS:
        raise HTTPException(404, 'ユースケースが見つかりません')
    with closing(progress_db()) as connection, connection:
        connection.execute(
            'INSERT INTO progress VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET done=excluded.done',
            (usecase_id, value.done),
        )
    return value


install_business_routes(app, IMPLEMENTATION, ROOT / 'business.db')
