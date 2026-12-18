"""Extract evidence from source syntax trees without importing or running source files."""
import ast
from functools import lru_cache
from importlib import import_module
from pathlib import PurePosixPath
import re

from pydantic import BaseModel, Field, field_validator

from .facts import SourceFile
from .additional_languages import collect
from .to_compat.project_design.specification import LAYER_NAMES, SourceFinding

LANGUAGES = {
    '.py': 'Python', '.rs': 'Rust', '.kt': 'Kotlin',
    '.js': 'JavaScript', '.jsx': 'JavaScript', '.mjs': 'JavaScript', '.cjs': 'JavaScript',
    '.ts': 'TypeScript', '.tsx': 'TypeScript', '.mts': 'TypeScript', '.cts': 'TypeScript',
    '.go': 'Go', '.java': 'Java', '.cs': 'C#',
    '.c': 'C', '.h': 'C', '.cpp': 'C++', '.cc': 'C++', '.cxx': 'C++',
    '.hpp': 'C++', '.hh': 'C++', '.hxx': 'C++',
}
GRAMMARS = {
    'Rust': ('tree_sitter_rust', 'language'),
    'Kotlin': ('tree_sitter_kotlin', 'language'),
    'JavaScript': ('tree_sitter_javascript', 'language'),
    'TypeScript': ('tree_sitter_typescript', 'language_typescript'),
    'TSX': ('tree_sitter_typescript', 'language_tsx'),
    'Go': ('tree_sitter_go', 'language'),
    'Java': ('tree_sitter_java', 'language'),
    'C#': ('tree_sitter_c_sharp', 'language'),
    'C': ('tree_sitter_c', 'language'),
    'C++': ('tree_sitter_cpp', 'language'),
}
METHODS = {'get', 'post', 'put', 'patch', 'delete', 'head', 'options'}
STATIC_PATH = re.compile(r'/[A-Za-z0-9_./{}:<>-]{0,130}')
LAYER_COMPONENTS = {
    'application': {'application', 'usecases', 'use_cases', 'controllers', 'routers', 'routes', 'presentation'},
    'domain': {'domain', 'entities', 'valueobjects', 'value_objects'},
    'infrastructure': {'infrastructure', 'infra', 'persistence', 'repositories', 'adapters'},
}


class UploadedSource(BaseModel):
    path: str = Field(min_length=1, max_length=180)
    content: str = Field(max_length=65_536)

    @field_validator('path')
    @classmethod
    def relative_source(cls, value):
        normalized = value.replace('\\', '/')
        parts = normalized.split('/')
        if (any(part in {'', '.', '..'} for part in parts)
                or any(character in normalized for character in ':\x00\r\n')
                or PurePosixPath(normalized).suffix.lower() not in LANGUAGES):
            raise ValueError('対応言語のソースファイルを相対パスで指定してください')
        return normalized


class SourceBatch(BaseModel):
    files: list[UploadedSource] = Field(min_length=1, max_length=16)


def classification(path, kind, name):
    # First prefer an explicitly named layer in the path. Name-based rules are hints for review.
    components = [part.casefold() for part in PurePosixPath(path).parts[:-1]]
    parts = [(layer, part) for part in reversed(components)
             for layer, names in LAYER_COMPONENTS.items() if part in names]
    lower = name.casefold().replace('_', '')
    layer, role, reason = 'unassigned', 'unassigned', ''
    if kind == 'route' or lower.endswith(('controller', 'handler', 'router', 'endpoint', 'screen')):
        layer, role, reason = 'application', 'boundary', 'ルート宣言または名前から候補化'
    elif lower.endswith(('usecase', 'interactor', 'coordinator', 'service')):
        layer, role, reason = 'application', 'control', '名前から候補化'
    elif lower.endswith(('repository', 'adapter', 'gateway', 'dao')):
        layer, reason = 'infrastructure', '名前から候補化'
    elif lower.endswith(('entity', 'valueobject')):
        layer, role, reason = 'domain', 'entity', '名前から候補化'
    if parts:
        layer, component = parts[0]
        reason = f'フォルダー `{component}` から候補化'
        if layer == 'domain' and kind in {'class', 'struct', 'enum'} and role == 'unassigned':
            role = 'entity'
    return layer, role, reason


def finding(path, kind, name, line, signature='', references=(), members=()):
    layer, role, reason = classification(path, kind, name)
    return SourceFinding(
        kind=kind, name=name[:150], line=line, signature=signature[:160],
        layer=layer, role=role, reason=reason,
        references=list(dict.fromkeys(item[:120] for item in references))[:12],
        members=list(dict.fromkeys(item[:100] for item in members))[:16],
    )


def python_type_name(node):
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def python_facts(path, content):
    try:
        tree = ast.parse(content, filename=path)
    except (SyntaxError, ValueError, RecursionError) as error:
        line = getattr(error, 'lineno', None)
        return [], [], [f'Pythonの構文を解析できません{f"（{line}行目）" if line else ""}。']
    imports = []
    found = []
    for statement in ast.walk(tree):
        if isinstance(statement, ast.Import):
            imports.extend(alias.name for alias in statement.names)
        elif isinstance(statement, ast.ImportFrom):
            prefix = '.' * statement.level + (statement.module or '')
            imports.extend(prefix + ('.' if statement.module else '') + alias.name for alias in statement.names)
        elif isinstance(statement, ast.ClassDef):
            members = [
                item.target.id for item in statement.body
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
            ]
            found.append(finding(path, 'class', statement.name, statement.lineno,
                                 references=filter(None, map(python_type_name, statement.bases)),
                                 members=members))
        elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = statement.args.posonlyargs + statement.args.args + statement.args.kwonlyargs
            signature = '(' + ', '.join(arg.arg for arg in arguments) + ')'
            found.append(finding(path, 'function', statement.name, statement.lineno, signature))
            for decorator in statement.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                if decorator.func.attr not in METHODS or not decorator.args:
                    continue
                route = decorator.args[0]
                if isinstance(route, ast.Constant) and isinstance(route.value, str) and STATIC_PATH.fullmatch(route.value):
                    found.append(finding(path, 'route', f'{decorator.func.attr.upper()} {route.value}',
                                         decorator.lineno, statement.name))
    return imports, found, []


def descendants(root, kind):
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type == kind:
            yield node
        stack.extend(reversed(node.named_children))


@lru_cache(maxsize=10)
def grammar(language):
    from tree_sitter import Language

    module, factory = GRAMMARS[language]
    return Language(getattr(import_module(module), factory)())


def tree_facts(path, language, content):
    try:
        from tree_sitter import Parser

        suffix = PurePosixPath(path).suffix.lower()
        variant = 'TSX' if suffix == '.tsx' else language
        parser = Parser(grammar(variant))
    except ModuleNotFoundError:
        return [], [], [f'{language}の構文解析には requirements.txt の依存関係が必要です。']
    data = content.encode('utf-8')
    root = parser.parse(data).root_node

    def source(node, byte_limit=None):
        end = min(node.end_byte, node.start_byte + byte_limit) if byte_limit else node.end_byte
        return data[node.start_byte:end].decode('utf-8', errors='ignore')

    if language not in {'Rust', 'Kotlin'}:
        if suffix == '.h' and root.has_error:
            alternate = Parser(grammar('C++')).parse(data).root_node
            if not alternate.has_error:
                root = alternate
                language = 'C++'
        imports, declarations = collect(path, language, root, source)
        found = []
        for item in declarations:
            record = finding(path, item.kind, item.name, item.line, item.signature, item.references, item.members)
            if item.boundary:
                record.role = 'boundary'
                if record.layer == 'unassigned':
                    record.layer = 'application'
                record.reason = 'JSXを含むコンポーネント候補'
            found.append(record)
        warnings = ['構文に不完全な部分があります。検出結果を確認してください。'] if root.has_error else []
        if suffix == '.h' and language == 'C++':
            warnings.append('ヘッダーはC++の構文規則で解析しました。')
        return imports, found, warnings

    found = []
    imports = []
    items = ({
        'struct_item': 'struct', 'enum_item': 'enum', 'trait_item': 'trait', 'function_item': 'function',
    } if language == 'Rust' else {
        'class_declaration': 'class', 'object_declaration': 'class', 'function_declaration': 'function',
    })
    trait_impls = {}
    if language == 'Rust':
        for node in descendants(root, 'impl_item'):
            owner = node.child_by_field_name('type')
            trait = node.child_by_field_name('trait')
            if owner and trait:
                trait_impls.setdefault(source(owner).split('<', 1)[0].rsplit('::', 1)[-1], []).append(
                    source(trait).split('<', 1)[0].rsplit('::', 1)[-1],
                )
    stack = [root]
    while stack:
        node = stack.pop()
        stack.extend(reversed(node.named_children))
        kind = items.get(node.type)
        name = node.child_by_field_name('name') if kind else None
        if name is not None:
            if language == 'Kotlin' and node.type == 'class_declaration':
                token = next((child.type for child in node.children if child.type in {'class', 'interface'}), '')
                if token == 'interface':
                    kind = 'interface'
            if node.type == 'function_item' and node.parent and node.parent.parent and node.parent.parent.type == 'impl_item':
                owner = node.parent.parent.child_by_field_name('type')
                symbol = f'{source(owner)}::{source(name)}' if owner else source(name)
            else:
                symbol = source(name)
            references = trait_impls.get(symbol, []) if kind in {'struct', 'enum'} else []
            members = []
            if language == 'Rust' and kind == 'struct':
                members = [source(field) for field in descendants(node, 'field_identifier')]
            if language == 'Kotlin' and kind in {'class', 'interface'}:
                direct = next((child for child in node.named_children if child.type == 'delegation_specifiers'), None)
                if direct:
                    for delegate in direct.named_children:
                        parent = next(descendants(delegate, 'user_type'), None)
                        if parent:
                            references.append(source(parent).split('<', 1)[0].rsplit('.', 1)[-1])
                constructor = next((child for child in node.named_children if child.type == 'primary_constructor'), None)
                if constructor:
                    for parameter in descendants(constructor, 'class_parameter'):
                        if any(child.type in {'val', 'var'} for child in parameter.children):
                            name_node = next((child for child in parameter.named_children if child.type == 'identifier'), None)
                            if name_node:
                                members.append(source(name_node))
            found.append(finding(path, kind, symbol, node.start_point.row + 1, references=references, members=members))
        if node.type in {'use_declaration', 'import'}:
            imports.append(source(node).removeprefix('use ').removeprefix('import ').strip(' ;'))
        if language == 'Rust' and node.type == 'call_expression':
            function = node.child_by_field_name('function')
            field = function.child_by_field_name('field') if function else None
            args = node.child_by_field_name('arguments')
            args = args.named_children if args else []
            if field and source(field) == 'route' and len(args) >= 2 and args[0].type == 'string_literal':
                url = source(args[0])[1:-1]
                if STATIC_PATH.fullmatch(url):
                    methods = set()
                    for call in descendants(args[1], 'call_expression'):
                        function = call.child_by_field_name('function')
                        if function:
                            field = function.child_by_field_name('field')
                            candidate = source(field or function).rsplit('::', 1)[-1]
                            if candidate in METHODS:
                                methods.add(candidate)
                    for method in sorted(methods):
                        found.append(finding(path, 'route', f'{method.upper()} {url}', node.start_point.row + 1))
        if language == 'Kotlin' and node.type in {'call_expression', 'annotation'}:
            # Accept only literal routes from recognizable Ktor or Spring call/annotation nodes.
            routes = re.match(r'@?(get|post|put|patch|delete|GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping)\s*\(\s*"([^"\n]+)"',
                              source(node, 240))
            if routes and STATIC_PATH.fullmatch(routes[2]):
                method = routes[1].removesuffix('Mapping').upper()
                found.append(finding(path, 'route', f'{method} {routes[2]}', node.start_point.row + 1))
    return imports, found, ['構文に不完全な部分があります。検出結果を確認してください。'] if root.has_error else []


def analyze_file(file):
    language = LANGUAGES[PurePosixPath(file.path).suffix.lower()]
    analyzer = python_facts if language == 'Python' else tree_facts
    args = (file.path, file.content) if language == 'Python' else (file.path, language, file.content)
    imports, found, diagnostics = analyzer(*args)
    ordered = sorted(found, key=lambda item: (item.kind != 'route', item.kind == 'function', item.line, item.name))
    unique = {(item.kind, item.name, item.line): item for item in ordered}
    if len(unique) > 40 or len(set(imports)) > 30:
        diagnostics.append('表示上限に達したため、一部の宣言またはインポートを省略しました。')
    if 'ヘッダーはC++の構文規則で解析しました。' in diagnostics:
        language = 'C++'
    return SourceFile(
        path=file.path, language=language,
        imports=list(dict.fromkeys(item[:160] for item in imports))[:30],
        findings=list(unique.values())[:40], diagnostics=diagnostics,
    )


def markdown_cell(value):
    return re.sub(r'[\r\n]+', ' ', str(value)).replace('\\', '\\\\').replace('|', '\\|').replace('<', '&lt;').replace('>', '&gt;')


def draft_proposal(files, title=''):
    title = markdown_cell(title.strip()) or 'ソース解析から作る企画書'
    lines = [f'# {title} — 企画書下書き', '', '## 確認が必要な企画項目', '',
             '- 背景・解決したい課題', '- 利用者・利用シーン', '- 目的と成功指標', '- 対象範囲・受け入れ条件',
             '', '## ソースから見つかった機能候補', '']
    routes = {}
    action = {
        'GET': '読み取り候補', 'POST': '登録・実行候補', 'PUT': '置換候補',
        'PATCH': '変更候補', 'DELETE': '削除候補', 'HEAD': 'メタデータ確認候補', 'OPTIONS': '許可操作の確認候補',
    }
    for file in files:
        for item in file.findings:
            if item.kind == 'route':
                routes.setdefault(item.name, f'{file.path}:{item.line}')
    for name, evidence in routes.items():
        method = name.split(' ', 1)[0]
        lines.append(f'- {markdown_cell(name)} · {action.get(method, "操作候補")} · {markdown_cell(evidence)}')
    if not routes:
        lines.append('- 対応する定型のルート宣言は見つかりませんでした。')
    lines.extend(['', '## コードから確認した宣言と出典', '',
                  '| 種別 | 宣言・ルート | 層の候補 | 出典 | 判定根拠 |',
                  '| --- | --- | --- | --- | --- |'])
    for file in files:
        for item in file.findings:
            values = (item.kind, item.name + item.signature if item.kind == 'function' else item.name,
                      LAYER_NAMES[item.layer], f'{file.path}:{item.line}',
                      ' / '.join(filter(None, (item.reason,
                                               '型の参照: ' + ', '.join(item.references) if item.references else '',
                                               '属性: ' + ', '.join(item.members) if item.members else ''))) or '要確認')
            lines.append('| ' + ' | '.join(markdown_cell(value) for value in values) + ' |')
    lines.extend(['', '## 検証項目のたたき台', '',
                  '- 機能候補ごとに、正常入力・不正入力・権限条件の期待結果を決める。',
                  '- 候補として検出したルートが実際の起動構成で公開されるか確認する。',
                  '', '## 解析対象', ''])
    for file in files:
        lines.append(f'- {markdown_cell(file.path)}（{file.language}）')
        for notice in file.diagnostics:
            lines.append('  - ' + markdown_cell(notice))
    return '\n'.join(lines) + '\n'
