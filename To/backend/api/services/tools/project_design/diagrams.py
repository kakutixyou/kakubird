"""Render reviewable design diagrams from the saved specification."""
from collections import defaultdict
from dataclasses import dataclass
from html import escape

from .specification import HARDWARE_NAMES, LAYER_NAMES, ROLE_NAMES

INK = '#213a32'
LINE = '#668477'
PALE = '#edf4ee'
WHITE = '#fffefa'
ACCENT = '#1b654d'


def xml(value):
    valid = ''.join(char for char in str(value) if char in '\t\n\r' or 0x20 <= ord(char) < 0xD800
                    or 0xE000 <= ord(char) <= 0xFFFD or 0x10000 <= ord(char) <= 0x10FFFF)
    return escape(valid, quote=True)


class Canvas:
    def __init__(self, label, width, height):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" '
            f'aria-label="{xml(label)}" font-family="system-ui,sans-serif">',
            f'<title>{xml(label)}</title>',
            '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto-start-reverse">'
            f'<path d="M0 0 L8 4 L0 8 Z" fill="{LINE}"/></marker></defs>',
        ]
        self.box(0, 0, width, height, '#f6f8f4', border='none', radius=0)

    def box(self, x, y, width, height, fill=WHITE, border=LINE, radius=8):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}" stroke="{border}"/>')

    def text(self, x, y, value, size=14, bold=False, center=False, limit=48):
        label = ' '.join(str(value).split())
        short = label if len(label) <= limit else label[:limit - 1] + '…'
        self.parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{INK}"'
                          f' font-weight="{650 if bold else 400}" text-anchor="{"middle" if center else "start"}">'
                          f'<title>{xml(label)}</title>{xml(short)}</text>')

    def edge(self, d, *, arrow=True, two_way=False, dashed=False):
        self.parts.append(f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1.6"'
                          + (' stroke-dasharray="5 4"' if dashed else '')
                          + (' marker-start="url(#arrow)"' if two_way else '')
                          + (' marker-end="url(#arrow)"' if arrow else '') + '/>')

    def finish(self):
        return ''.join(self.parts) + '</svg>'


@dataclass(frozen=True)
class Diagram:
    id: str
    title: str
    note: str
    svg: str


def empty_diagram(id, title, note):
    canvas = Canvas(title, 840, 90)
    canvas.text(24, 51, note)
    return Diagram(id, title, note, canvas.finish())


def state_groups(implementation):
    groups = []
    for resource in implementation['resources']:
        transitions = defaultdict(list)
        for operation in resource['operations']:
            rule = operation['transition']
            if rule is not None:
                transitions[rule['field']].append((rule['from_value'], rule['to_value'], operation['path']))
        for field in resource['fields']:
            if field['name'] in transitions:
                groups.append((resource['label'], field, transitions[field['name']]))
    return groups


def state_diagram(implementation):
    groups = state_groups(implementation)
    title = '状態遷移図'
    if not groups:
        return empty_diagram('state', title, '初期値を持つ列挙属性と、状態遷移APIを登録すると図を生成します。')
    # Each transition gets its own row on the right; parallel and reverse edges remain distinguishable.
    state_height = 70
    sections = [92 + max(len(field['choices']) * state_height, len(transitions) * 32)
                for _, field, transitions in groups]
    width = max(1020, 770 + 12 * max(len(group[2]) for group in groups))
    label_x = width - 430
    canvas = Canvas(title, width, 22 + sum(sections))
    top = 20
    for (name, field, transitions), height in zip(groups, sections):
        canvas.box(16, top, width - 32, height - 12)
        canvas.text(34, top + 27, f'{name} / {field["name"]}', size=17, bold=True)
        ids = {choice: top + 90 + index * state_height for index, choice in enumerate(field['choices'])}
        first = ids[field['default']]
        canvas.edge(f'M 44 {first} H 84')
        canvas.text(32, first - 10, '初期', size=12)
        for index, (source, target, path) in enumerate(transitions):
            start, end = ids[source], ids[target]
            rail = 290 + index * 12
            label_y = top + 70 + 32 * index
            canvas.edge(f'M 250 {start - 9} H {rail} V {end + 9} H 250')
            canvas.text(label_x, label_y, f'{source} → {target}', bold=True, limit=23)
            canvas.text(label_x, label_y + 14, f'POST {path}', size=11, limit=66)
        for choice, y in ids.items():
            canvas.box(84, y - 20, 166, 40, PALE if choice == field['default'] else WHITE)
            canvas.text(167, y + 5, choice, center=True, limit=11)
        top += height
    return Diagram('state', title, '生成対象になった業務APIの初期状態と遷移条件です。', canvas.finish())


def hardware_diagram(hardware):
    title = 'ハードウェア構成図'
    if not hardware.devices:
        return empty_diagram('hardware', title, '端末・サーバー・機器を追加すると接続図を生成します。')
    positions = {item.id: (40 + i % 3 * 330, 66 + i // 3 * 125)
                 for i, item in enumerate(hardware.devices)}
    names = {item.id: item.name for item in hardware.devices}
    bottom = 66 + ((len(hardware.devices) + 2) // 3) * 125
    canvas = Canvas(title, 1040, bottom + 29 + len(hardware.connections) * 24)
    canvas.text(40, 37, title, size=20, bold=True)
    # Number the links and repeat their full interface names below the topology.
    for index, link in enumerate(hardware.connections, 1):
        sx, sy = positions[link.source]
        tx, ty = positions[link.target]
        sy += 45
        ty += 45
        rightward = tx >= sx
        start = sx + (270 if rightward else 0)
        end = tx + (270 if tx <= sx else 0)
        start_rail = start + (12 if rightward else -12)
        end_rail = end + (12 if tx <= sx else -12)
        # Use the spaces between device rows and columns so wires do not run through devices.
        gutter = sy + 50 + index % 5 * 4
        canvas.edge(f'M {start} {sy} H {start_rail} V {gutter} H {end_rail} V {ty} H {end}',
                    two_way=link.bidirectional)
        canvas.text(start_rail + 4, gutter - 3, str(index), size=11)
        arrow = '↔' if link.bidirectional else '→'
        canvas.text(42, bottom + index * 24, f'{index}. {names[link.source]} {arrow} {names[link.target]} · {link.interface}', limit=105)
    for item in hardware.devices:
        x, y = positions[item.id]
        canvas.box(x, y, 270, 90)
        canvas.text(x + 13, y + 25, item.name, size=16, bold=True, limit=17)
        canvas.text(x + 13, y + 49, ' / '.join(filter(None, (HARDWARE_NAMES[item.kind], item.location))), limit=23)
        canvas.text(x + 13, y + 72, item.workload or item.requirements, size=12, limit=25)
    return Diagram('hardware', title, '登録された機器・配置・接続方式を表示します。機器要件は設計データにも残ります。', canvas.finish())


def layer_diagram(document):
    title = '層別クラス設計図'
    groups = defaultdict(list)
    positions = {}
    edges = [(item.source, item.target, False) for item in document.relationships]
    manual_sources = {(item.source_ref, item.name): item.id for item in document.classes if item.source_ref}
    for item in document.classes:
        groups[item.layer].append((item.id, item.name, ROLE_NAMES[item.role], item.source_ref or '設計クラス'))
    kinds = {'class', 'struct', 'enum', 'trait', 'interface'}
    known = defaultdict(list)
    typed = []
    for file in document.source_files:
        for item in file.findings:
            if item.kind not in kinds:
                continue
            reference = f'{file.path}:{item.line}'
            candidate = manual_sources.get((reference, item.name))
            key = candidate or f'source:{reference}:{item.kind}:{item.name}'
            if not candidate:
                groups[item.layer].append((key, item.name, ROLE_NAMES[item.role], reference))
            known[file.language, item.name].append((file.path, key))
            typed.append((file, item, key))
    # Connect a detected base or trait only when it resolves to one analyzed type.
    for file, item, key in typed:
        for target in item.references:
            matches = known[file.language, target]
            local = [match for match in matches if match[0] == file.path]
            candidates = local or matches
            if len(candidates) == 1 and candidates[0][1] != key:
                edges.append((key, candidates[0][1], True))
    if not groups:
        return empty_diagram('layers', title, '設計クラスを追加するか、ソースコードを解析してください。')
    capacity = 35
    height = 114 + min(capacity, max(map(len, groups.values()))) * 78
    canvas = Canvas(title, 1200, height)
    for i, (layer, label) in enumerate(LAYER_NAMES.items()):
        x = 10 + 300 * i
        canvas.box(x, 18, 280, height - 36, PALE, border='#c2d5c8')
        canvas.text(x + 140, 50, label, size=16, bold=True, center=True)
        for index, (key, _, _, _) in enumerate(groups[layer][:capacity]):
            if key:
                positions[key] = (x + 12, 69 + index * 78)
    for index, (source, target, detected) in enumerate(edges):
        if source not in positions or target not in positions:
            continue
        sx, sy = positions[source]
        tx, ty = positions[target]
        start, end = (sx + 256, tx) if tx > sx else (sx, tx + 256)
        if sx == tx:
            end = tx
        turn = start + (5 + index % 5 * 4) * (1 if tx > sx else -1)
        canvas.edge(f'M {start} {sy + 29} H {turn} V {ty + 29} H {end}', dashed=detected)
    for i, layer in enumerate(LAYER_NAMES):
        x = 22 + 300 * i
        for index, (_, name, role, evidence) in enumerate(groups[layer][:capacity]):
            y = 69 + index * 78
            canvas.box(x, y, 256, 65)
            canvas.text(x + 10, y + 21, name, bold=True, limit=22)
            canvas.text(x + 10, y + 38, role, size=12)
            canvas.text(x + 10, y + 54, evidence, size=11, limit=40)
        if len(groups[layer]) > capacity:
            canvas.text(x, height - 28, f'他 {len(groups[layer]) - capacity} 件は設計データを参照', size=12)
    return Diagram('layers', title, '設計クラスとソースから候補化した型です。破線は、解析したファイル内で対象が一つに決まった継承・実装関係です。', canvas.finish())


def sequence_diagram(usecase):
    title = f'シーケンス図 · {usecase.name}'
    rows = [step for step in usecase.workflow]
    by_id = {step.id: step for step in rows}
    transfers = []
    for step in rows:
        transfers.append((step, None, ''))
        for target, branch in ((step.next_id, '成功' if step.kind == 'decision' else ''), (step.failure_id, '失敗')):
            if target and (branch or by_id[target].lane != step.lane):
                transfers.append((step, by_id[target], branch))
    height = 96 + len(transfers) * 52
    canvas = Canvas(title, 900, height)
    actor_x = {'customer': 220, 'system': 680}
    for lane, text in [('customer', '顧客'), ('system', 'システム')]:
        x = actor_x[lane]
        canvas.box(x - 96, 18, 192, 44)
        canvas.text(x, 44, text, size=16, bold=True, center=True)
        canvas.edge(f'M {x} 62 V {height - 16}', arrow=False, dashed=True)
    for index, (step, target, branch) in enumerate(transfers):
        y = 88 + 52 * index
        x = actor_x[step.lane]
        if target is None:
            canvas.box(x - 118, y - 12, 236, 35, '#e6f0e9')
            canvas.text(x, y + 11, step.label, center=True, limit=15)
            continue
        to = actor_x[target.lane]
        if x == to:
            canvas.edge(f'M {x} {y} h 44 v 17 H {x}', dashed=branch == '失敗')
            canvas.text(x + 57, y + 9, f'{branch} → {target.label}', size=12, limit=12)
        else:
            canvas.edge(f'M {x} {y} H {to}', dashed=branch == '失敗')
            canvas.text(450, y - 7, ' · '.join(filter(None, (branch, target.label))), center=True, limit=28)
    return Diagram(f'sequence-{usecase.id}', title,
                   '業務フローの順序と担当間の受け渡しです。分岐は接続先を示します。', canvas.finish())



def timing_diagram(signals):
    title = 'タイミング図'
    active = [signal for signal in signals if signal.points]
    if not active:
        return empty_diagram('timing', title, '信号と変化時刻（ms）を入力するとタイミング図を生成します。')
    final_time = max(point.time_ms for signal in active for point in signal.points)
    horizon = final_time + max(1, round(final_time / 8))
    height = 100 + len(active) * 88
    canvas = Canvas(title, 1100, height)
    canvas.text(28, 28, '設計タイミング (ms)', size=18, bold=True)
    left, right = 195, 1065

    def x(time_ms):
        return round(left + (right - left) * time_ms / horizon, 2)

    for index, signal in enumerate(active):
        y = 66 + index * 88
        canvas.box(12, y - 17, 1075, 72, border='#d6e0d9')
        canvas.text(25, y + 20, signal.name, bold=True, limit=12)
        high_low = all(point.value.upper() in {'HIGH', 'LOW', '0', '1'}
                       for point in signal.points)
        last_y = None
        for step, point in enumerate(signal.points):
            end = signal.points[step + 1].time_ms if step + 1 < len(signal.points) else horizon
            level = y + (8 if point.value.upper() in {'HIGH', '1'} else 35) if high_low else y + 26
            start_x, end_x = x(point.time_ms), x(end)
            curve = f'M {start_x} {last_y} V {level}' if last_y is not None else f'M {start_x} {level}'
            canvas.edge(f'{curve} H {end_x}', arrow=False)
            if not high_low and end_x - start_x > 32:
                canvas.text(start_x + 5, level - 8, point.value, size=11, limit=max(3, int((end_x - start_x) / 8)))
            last_y = level
            if point.time_ms > 0:
                canvas.text(start_x + 3, y + 53, point.time_ms, size=10)
    for tick in sorted({round(horizon * index / 5) for index in range(6)}):
        tick_x = x(tick)
        canvas.edge(f'M {tick_x} {height - 18} v -9', arrow=False)
        canvas.text(tick_x, height - 5, tick, center=True, size=11, limit=10)
    return Diagram('timing', title, '指定した時刻を描いた設計図です。実測値からの解析は含みません。', canvas.finish())

def render_design(document, implementation):
    return [
        state_diagram(implementation),
        hardware_diagram(document.hardware),
        layer_diagram(document),
        timing_diagram(document.timing),
        *(sequence_diagram(case) for case in document.usecase_items if case.workflow),
    ]
