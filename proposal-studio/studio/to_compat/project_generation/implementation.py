"""Compile declared API candidates and class fields into a runnable contract."""
from collections import defaultdict
from dataclasses import dataclass
import re

from ..project_collaboration.model import Document
from ..project_collaboration.traceability import Endpoint

SEGMENT = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*')
PARAMETER = re.compile(r'\{[A-Za-z_][A-Za-z0-9_]*\}')
FIELD_NAME = re.compile(r'[^\s:!(),=<>|]+(?: [^\s:!(),=<>|]+)*')
ENUM = re.compile(r'enum\(([^()]+)\)(?:=(.+))?')
NUMBER = re.compile(r'(int|number)(?:>=(-?[0-9]+(?:\.[0-9]+)?))?')
RESERVED_PATHS = ('/api/plan', '/api/use-cases', '/__workspace', '/style.css',
                  '/script.js', '/business.js', '/workflow.js')
OPERATIONS = {
    ('GET', False): 'list', ('GET', True): 'get', ('POST', False): 'create',
    ('PUT', True): 'replace', ('PATCH', True): 'update', ('DELETE', True): 'delete',
}


@dataclass(frozen=True)
class Route:
    endpoint: Endpoint
    collection: str
    operation: str
    parameter: str | None


def parse_route(endpoint: Endpoint) -> Route:
    path = endpoint.path
    if any(path == prefix or path.startswith(prefix + '/') for prefix in RESERVED_PATHS):
        raise ValueError('生成アプリが使用する予約済みパスです。')
    parts = path[1:].split('/')
    params = [i for i, part in enumerate(parts) if PARAMETER.fullmatch(part)]
    if len(params) > 1 or any(not SEGMENT.fullmatch(part) and i not in params
                              for i, part in enumerate(parts)):
        raise ValueError('静的なコレクションと、最大1個のパス変数を指定してください。')
    position = params[0] if params else None
    if position == 0:
        raise ValueError('パス変数の前にコレクションが必要です。')
    if endpoint.transition is not None:
        if endpoint.method != 'POST' or position != len(parts) - 2:
            raise ValueError('状態遷移には POST /コレクション/{id}/操作 を使ってください。')
        operation = 'transition'
    else:
        if position is not None and position != len(parts) - 1:
            raise ValueError('操作付きURLには状態遷移ルールを指定してください。')
        operation = OPERATIONS.get((endpoint.method, position is not None))
        if operation is None:
            raise ValueError('登録・一覧、またはID付きの取得・更新・削除を指定してください。')
    return Route(endpoint, '/' + '/'.join(parts[:position]), operation,
                 parts[position][1:-1] if position is not None else None)


def parse_field(raw: str) -> dict:
    name, colon, type_spec = raw.strip().partition(':')
    name = name.strip()
    if not FIELD_NAME.fullmatch(name) or name in {'id', '__proto__', 'constructor', 'prototype'}:
        raise ValueError(f'属性名「{name}」を使用できません。')
    spec = type_spec.strip() if colon else 'text'
    required = spec.endswith('!')
    spec = spec.removesuffix('!').strip()
    result = {'name': name, 'type': spec, 'required': required}
    if spec in {'text', 'bool', 'date'}:
        return result
    enum = ENUM.fullmatch(spec)
    if enum:
        choices = [value.strip() for value in enum[1].split('|')]
        default = enum[2].strip() if enum[2] else None
        if not all(choices) or len(set(choices)) != len(choices) or default not in [None, *choices]:
            raise ValueError(f'属性「{name}」の選択肢または初期値が不正です。')
        return {**result, 'type': 'enum', 'choices': choices, 'default': default}
    numeric = NUMBER.fullmatch(spec)
    if numeric and not (numeric[1] == 'int' and numeric[2] and '.' in numeric[2]):
        result['type'] = numeric[1]
        if numeric[2] is not None:
            result['min'] = int(numeric[2]) if numeric[1] == 'int' else float(numeric[2])
        return result
    raise ValueError(f'属性「{name}」の型または制約を確認してください。')


def compile_implementation(document: Document) -> dict:
    groups = defaultdict(list)
    issues = []
    classes = {node.id: node for node in document.classes}
    usecases = {case.id: case for case in document.usecase_items}
    api_cases = defaultdict(list)
    case_classes = defaultdict(set)
    case_screens = defaultdict(set)
    screens = {screen.id: screen.name for screen in document.screens}
    for trace in document.traces:
        if trace.usecase_id not in usecases:
            continue
        if trace.target_type == 'api':
            api_cases[trace.target_id].append(trace.usecase_id)
        if trace.target_type == 'class' and trace.target_id in classes:
            case_classes[trace.usecase_id].add(trace.target_id)
        if trace.target_type == 'screen' and trace.target_id in screens:
            case_screens[trace.usecase_id].add(trace.target_id)

    def report(endpoint, reason):
        issues.append({'method': endpoint.method, 'path': endpoint.path, 'reason': str(reason)})

    for endpoint in document.endpoints:
        try:
            route = parse_route(endpoint)
        except ValueError as error:
            report(endpoint, error)
        else:
            groups[route.collection].append(route)

    resources = {}
    addresses = set()
    for path, routes in groups.items():
        explicit = {route.endpoint.entity_id for route in routes if route.endpoint.entity_id}
        cases = {case_id for route in routes for case_id in api_cases[route.endpoint.id]}
        traced = {class_id for case_id in cases for class_id in case_classes[case_id]}
        matching = {node.id for node in classes.values() if node.name.casefold() in {
            path.rsplit('/', 1)[-1].casefold(), path.rsplit('/', 1)[-1].casefold().removesuffix('s'),
        }}
        # 明示された業務クラスを優先し、次にユースケースの対応、最後に名前の一致を使う。
        candidates = explicit or traced or matching
        try:
            if len(candidates) > 1 or candidates.difference(classes):
                raise ValueError('このコレクションの業務クラスを1つ指定してください。')
            class_id = next(iter(candidates), None)
            key = class_id or routes[0].endpoint.id
            entity = classes.get(class_id)
            fields = [parse_field(raw) for raw in entity.attributes] if entity and entity.attributes else [
                {'name': 'name', 'type': 'text', 'required': True},
                {'name': 'description', 'type': 'text', 'required': False},
            ]
            if len({field['name'] for field in fields}) != len(fields):
                raise ValueError('クラスに重複した属性名があります。')
        except ValueError as error:
            for route in routes:
                report(route.endpoint, error)
            continue
        resource = resources.setdefault(key, {
            'id': key, 'label': entity.name if entity else path.rsplit('/', 1)[-1],
            'fields': fields, 'screen_names': [], 'operations': [],
        })
        for route in routes:
            endpoint = route.endpoint
            case_ids = api_cases[endpoint.id]
            transition = None
            if route.operation == 'transition':
                transition = endpoint.transition.model_dump()
                field_name = transition['field'].strip()
                field = next((candidate for candidate in resource['fields']
                              if candidate['name'] == field_name), None)
                source = transition['from_value'].strip()
                target = transition['to_value'].strip()
                if (field is None or field['type'] != 'enum' or not field.get('default')
                        or source not in field['choices'] or target not in field['choices']
                        or source == target):
                    report(endpoint, '状態属性に初期値付きの enum を定義し、異なる遷移元・遷移先を指定してください。')
                    continue
                transition.update(field=field_name, from_value=source, to_value=target)
            normalized = PARAMETER.sub('{id}', endpoint.path) if route.parameter else endpoint.path
            address = (endpoint.method, normalized)
            if address in addresses:
                report(endpoint, 'パス変数名を除くと同じルートが既にあります。')
                continue
            addresses.add(address)
            if transition:
                field['managed'] = True
            for case_id in case_ids:
                for screen_id in screens:
                    name = screens[screen_id]
                    if screen_id in case_screens[case_id] and name not in resource['screen_names']:
                        resource['screen_names'].append(name)
            resource['operations'].append({
                'method': endpoint.method, 'path': endpoint.path, 'parameter': route.parameter,
                'operation': route.operation, 'transition': transition,
                'use_cases': [usecases[case_id].name for case_id in case_ids],
            })
    active = [resource for resource in resources.values() if resource['operations']]
    return {'resources': active, 'issues': issues}
