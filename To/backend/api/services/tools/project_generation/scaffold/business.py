"""implementation.json に定義された業務ルールとSQLite保存を実行する。

values_for が入力と状態項目を検証する。Records.apply が操作を進め、
Records.get / list が保存済みレコードを取り出す。HTTPの入口は
install_business_routes で、元のAPI候補との対応は implementation.json にある。
"""
from contextlib import contextmanager
from datetime import date
import json
import math
import sqlite3
from uuid import uuid4

from fastapi import HTTPException, Request, Response


def check_value(field, value):
    name = field['name']
    kind = field['type']
    error = None
    if value is None:
        if field['required']:
            error = '必須項目です'
    elif kind == 'text':
        if not isinstance(value, str) or len(value) > 4000:
            error = '4000文字以内のテキストを指定してください'
        elif field['required'] and not value.strip():
            error = '必須項目です'
    elif kind in {'int', 'number'}:
        if (type(value) not in {int, float} or abs(value) > 9_007_199_254_740_991
                or not math.isfinite(value) or (kind == 'int' and type(value) is not int)):
            error = '有効な整数を指定してください' if kind == 'int' else '有効な数値を指定してください'
        elif 'min' in field and value < field['min']:
            error = f'{field["min"]:g} 以上を指定してください'
    elif kind == 'bool' and type(value) is not bool:
        error = 'true または false を指定してください'
    elif kind == 'enum' and value not in field['choices']:
        error = '定義された選択肢から指定してください'
    elif kind == 'date':
        try:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError:
            error = 'YYYY-MM-DD 形式の日付を指定してください'
    if error:
        raise HTTPException(422, f'{name}: {error}。')


def values_for(resource, incoming, operation, current=None):
    fields = {field['name']: field for field in resource['fields']}
    unknown = incoming.keys() - fields.keys()
    if unknown:
        raise HTTPException(422, '未定義の項目: ' + ', '.join(sorted(unknown)))
    result = {}
    for name, field in fields.items():
        # 状態遷移専用の項目は通常の編集で変更させず、遷移条件を常に確認する。
        if field.get('managed'):
            if name in incoming:
                raise HTTPException(422, f'{name} は状態遷移APIで変更してください。')
            value = current[name] if current is not None else field.get('default')
        elif name in incoming:
            value = incoming[name]
        elif operation == 'update':
            value = current.get(name)
        else:
            value = field.get('default')
        check_value(field, value)
        result[name] = value
    return result


class Records:
    def __init__(self, path):
        self.path = path
        with self.connection() as connection:
            connection.execute(
                'CREATE TABLE IF NOT EXISTS records (resource TEXT NOT NULL, id TEXT NOT NULL, '
                'data TEXT NOT NULL, PRIMARY KEY (resource, id))'
            )

    @contextmanager
    def connection(self, write=False):
        connection = sqlite3.connect(self.path, timeout=5)
        try:
            with connection:
                if write:
                    # 現在の状態を読む前に書き込みを確保し、同じ遷移の二重実行を防ぐ。
                    connection.execute('BEGIN IMMEDIATE')
                yield connection
        finally:
            connection.close()

    def list(self, resource):
        with self.connection() as connection:
            rows = connection.execute(
                'SELECT id, data FROM records WHERE resource=? ORDER BY rowid DESC', (resource,),
            )
            return [{'id': key, **json.loads(data)} for key, data in rows]

    @staticmethod
    def get(connection, resource, key):
        record = connection.execute(
            'SELECT data FROM records WHERE resource=? AND id=?', (resource, key),
        ).fetchone()
        if record is None:
            raise HTTPException(404, '対象のレコードが見つかりません。')
        return json.loads(record[0])

    def apply(self, resource, operation, key=None, incoming=None, transition=None):
        resource_id = resource['id']
        if operation == 'list':
            return self.list(resource_id)
        if operation == 'get':
            with self.connection() as connection:
                return {'id': key, **self.get(connection, resource_id, key)}
        with self.connection(write=True) as connection:
            if operation == 'create':
                key = str(uuid4())
                data = values_for(resource, incoming, operation)
                connection.execute(
                    'INSERT INTO records VALUES (?, ?, ?)',
                    (resource_id, key, json.dumps(data, ensure_ascii=False)),
                )
                return {'id': key, **data}
            current = self.get(connection, resource_id, key)
            if operation == 'delete':
                connection.execute('DELETE FROM records WHERE resource=? AND id=?', (resource_id, key))
                return Response(status_code=204)
            if operation == 'transition':
                field = transition['field']
                if current[field] != transition['from_value']:
                    raise HTTPException(409, f'{field} が「{transition["from_value"]}」のときだけ実行できます。')
                data = {**current, field: transition['to_value']}
            else:
                data = values_for(resource, incoming, operation, current)
            connection.execute(
                'UPDATE records SET data=? WHERE resource=? AND id=?',
                (json.dumps(data, ensure_ascii=False), resource_id, key),
            )
            return {'id': key, **data}


def install_business_routes(app, contract, database):
    records = Records(database)
    resources = {resource['id']: resource for resource in contract['resources']}

    @app.get('/__workspace/records/{resource_id}', include_in_schema=False)
    def workspace_records(resource_id: str):
        if resource_id not in resources:
            raise HTTPException(404, '対象の業務データが見つかりません。')
        return records.list(resource_id)

    def make_handler(resource, spec):
        operation = spec['operation']
        parameter = spec['parameter']

        def read_or_apply(request: Request):
            key = str(request.path_params[parameter]) if parameter is not None else None
            return records.apply(resource, operation, key, transition=spec['transition'])

        def write(request: Request, incoming: dict):
            key = str(request.path_params[parameter]) if parameter is not None else None
            return records.apply(resource, operation, key, incoming)

        return write if operation in {'create', 'replace', 'update'} else read_or_apply

    for resource in resources.values():
        for spec in resource['operations']:
            parameter = spec['parameter']
            # 企画書のパス変数名を保ち、実体はSQLiteに保存するUUIDに限定する。
            path = spec['path'].replace('{' + parameter + '}', '{' + parameter + ':uuid}') if parameter else spec['path']
            app.add_api_route(
                path, make_handler(resource, spec), methods=[spec['method']],
                status_code={'create': 201, 'delete': 204}.get(spec['operation'], 200),
                response_model=None,
            )
