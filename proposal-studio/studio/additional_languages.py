"""Collect declarations, source relations and selected HTTP route forms from syntax nodes."""
from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re

DECLARATIONS = {
    'class_declaration': 'class', 'class_specifier': 'class', 'record_declaration': 'class',
    'interface_declaration': 'interface', 'struct_declaration': 'struct', 'struct_specifier': 'struct',
    'enum_declaration': 'enum', 'enum_specifier': 'enum', 'union_specifier': 'struct',
    'function_declaration': 'function', 'function_definition': 'function',
    'method_declaration': 'function', 'function_signature': 'function', 'method_definition': 'function',
}
IMPORTS = {
    'import_statement', 'import_spec', 'import_declaration', 'using_directive', 'preproc_include',
}
BASES = {
    'class_heritage', 'superclass', 'super_interfaces', 'extends_interfaces', 'base_list',
    'base_class_clause',
}
MEMBERS = {
    'field_definition', 'public_field_definition', 'field_declaration', 'property_declaration',
    'property_signature', 'enum_constant', 'enum_member_declaration', 'enumerator',
}
NAMELESS_TYPES = {'identifier', 'field_identifier', 'property_identifier', 'type_identifier'}
LITERAL = re.compile(r'(?P<quote>["\x27`])(?P<value>[^"\x27`\n\\]{1,145})(?P=quote)')
ROUTE = re.compile(r'/[A-Za-z0-9_./{}:*<>-]{0,130}')
METHODS = {'GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'}
SPRING_METHODS = {f'{verb.title()}Mapping': verb for verb in METHODS}
SHARP_METHODS = {f'Http{verb.title()}': verb for verb in METHODS}


@dataclass
class Declaration:
    kind: str
    name: str
    line: int
    signature: str = ''
    references: list[str] = field(default_factory=list)
    members: list[str] = field(default_factory=list)
    boundary: bool = False


def walk(node):
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.named_children))


def qualified_name(node, source):
    if node is None:
        return ''
    if node.type in NAMELESS_TYPES or node.type in {'qualified_identifier', 'scoped_identifier', 'operator_name'}:
        return source(node)
    for field_name in ('name', 'declarator'):
        child = node.child_by_field_name(field_name)
        if child is not None:
            value = qualified_name(child, source)
            if value:
                return value
    return ''


def literal(node, source):
    if node is None:
        return None
    text = source(node, 150).strip()
    match = LITERAL.fullmatch(text)
    if match and not (match['quote'] == '`' and '${' in match['value']):
        return match['value']
    return None


def bases(node, source):
    result = []
    for branch in node.named_children:
        if branch.type not in BASES:
            continue
        for item in walk(branch):
            if item.type in {'type_identifier', 'identifier'}:
                result.append(source(item))
    return list(dict.fromkeys(result))


def attributes(body, source):
    result = []
    if body is None:
        return result
    for member in body.named_children:
        if member.type not in MEMBERS:
            continue
        field = member.child_by_field_name('property') or member.child_by_field_name('name')
        name = qualified_name(field, source)
        if name:
            result.append(name)
            continue
        for component in member.named_children:
            if component.type in {'variable_declarator', 'field_identifier', 'init_declarator'}:
                name = qualified_name(component, source)
                if name:
                    result.append(name)
            elif component.type == 'variable_declaration':
                result.extend(name for child in component.named_children
                              if child.type == 'variable_declarator' and (name := qualified_name(child, source)))
    return list(dict.fromkeys(result))


def jsx_in(node):
    return any(child.type in {'jsx_element', 'jsx_self_closing_element', 'jsx_fragment'} for child in walk(node))


def type_or_callable(node, language, source):
    kind = DECLARATIONS.get(node.type)
    named = node.child_by_field_name('name')
    body = node.child_by_field_name('body')
    callable_node = node
    if node.type == 'type_spec' and language == 'Go':
        body_type = node.child_by_field_name('type')
        if body_type is None:
            return None
        kind = {'struct_type': 'struct', 'interface_type': 'interface'}.get(body_type.type)
        body = next(iter(body_type.named_children), None) if kind == 'struct' else body_type
    if node.type == 'variable_declarator' and language in {'JavaScript', 'TypeScript'}:
        value = node.child_by_field_name('value')
        if value is not None and value.type in {'arrow_function', 'function_expression', 'generator_function'}:
            kind, callable_node = 'function', value
            body = value.child_by_field_name('body')
    if kind is None:
        return None
    # A C/C++ struct occurrence inside a parameter is a reference, not a declaration.
    if node.type in {'class_specifier', 'struct_specifier', 'enum_specifier', 'union_specifier'} and body is None:
        return None
    declarator = node.child_by_field_name('declarator')
    name = qualified_name(named or declarator, source)
    if not name:
        return None
    params = callable_node.child_by_field_name('parameters')
    if params is None and declarator is not None:
        function = next((part for part in walk(declarator) if part.type == 'function_declarator'), None)
        params = function.child_by_field_name('parameters') if function is not None else None
    signature = ' '.join(source(params, 150).split()) if params is not None else ''
    boundary = (language in {'JavaScript', 'TypeScript'} and kind == 'function'
                and name[0].isupper() and body is not None and jsx_in(body))
    return Declaration(kind, name, node.start_point.row + 1, signature, bases(node, source),
                       attributes(body, source) if kind != 'function' else [], boundary)


def first_argument(node):
    args = node.child_by_field_name('arguments')
    if args is None:
        args = next((item for item in node.named_children if item.type.endswith('argument_list')), None)
    if args is None or not args.named_children:
        return None
    first = args.named_children[0]
    if first.type in {'argument', 'attribute_argument', 'element_value_pair'} and first.named_children:
        return first.named_children[-1]
    return first


def route_match(node, language, source):
    value = literal(first_argument(node), source)
    if value is None:
        return None
    verb = ''
    function = node.child_by_field_name('function')
    annotation = node.child_by_field_name('name')
    if annotation is not None:
        suffix = source(annotation, 100).rsplit('.', 1)[-1]
        if language == 'Java' and node.type == 'annotation':
            verb = SPRING_METHODS.get(suffix, 'ANY' if suffix == 'RequestMapping' else '')
        elif language == 'C#' and node.type == 'attribute':
            verb = SHARP_METHODS.get(suffix, '')
            if verb and not value.startswith('/'):
                value = '/' + value
    if function is not None and node.type in {'invocation_expression', 'call_expression'}:
        name = source(function, 120).strip()
        receiver, _, member = name.rpartition('.')
        if language in {'JavaScript', 'TypeScript'} and receiver in {'app', 'router', 'server', 'api', 'fastify'}:
            if member.upper() in METHODS:
                verb = member.upper()
        elif language == 'Go' and member in {'Handle', 'HandleFunc'}:
            marker, sep, path = value.partition(' ')
            verb, value = (marker, path) if sep and marker in METHODS else ('ANY', value)
        elif language == 'Go' and receiver.rsplit('.', 1)[-1] in {'r', 'router', 'app', 'group', 'mux', 'e'}:
            if member.upper() in METHODS:
                verb = member.upper()
        elif language == 'C#' and member.startswith('Map') and member[3:].upper() in METHODS:
            verb = member[3:].upper()
    if verb and ROUTE.fullmatch(value):
        return f'{verb} {value}'
    return None


def next_route(path, declaration):
    """Derive only simple Next.js App Router paths with explicit handler exports."""
    parts = PurePosixPath(path).parts
    if declaration.name not in METHODS or parts[-1] not in {'route.ts', 'route.js'} or 'app' not in parts[:-1]:
        return None
    rest = parts[parts.index('app') + 1:-1]
    converted = []
    for item in rest:
        if re.fullmatch(r'\([A-Za-z0-9_-]+\)', item):
            continue
        if re.fullmatch(r'\[[A-Za-z_][A-Za-z0-9_]*\]', item):
            item = '{' + item[1:-1] + '}'
        if not re.fullmatch(r'(?:[A-Za-z0-9_-]+|\{[A-Za-z_][A-Za-z0-9_]*\})', item):
            return None
        converted.append(item)
    return f'{declaration.name} /' + '/'.join(converted)


def collect(path, language, root, source):
    declarations = []
    imports = []
    for node in walk(root):
        item = type_or_callable(node, language, source)
        if item:
            declarations.append(item)
            if (language in {'TypeScript', 'JavaScript'} and node.parent is not None
                    and node.parent.type == 'export_statement'):
                route = next_route(path, item)
                if route:
                    declarations.append(Declaration('route', route, item.line, item.name))
        if node.type in IMPORTS:
            if language == 'Go' and node.type == 'import_declaration':
                continue
            reference = node.child_by_field_name('source') or node.child_by_field_name('path')
            raw = source(reference or node, 180)
            imports.append(raw.removeprefix('import ').removeprefix('using ').removeprefix('#include ').strip(' ;'))
        route = route_match(node, language, source) if node.type in {
            'annotation', 'attribute', 'call_expression', 'invocation_expression',
        } else None
        if route:
            declarations.append(Declaration('route', route, node.start_point.row + 1))
    return imports, declarations
