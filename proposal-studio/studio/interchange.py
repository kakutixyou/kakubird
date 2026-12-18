"""Read only design data inside a To ZIP and produce a compatible proposal package."""
import json
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .facts import SourceFile
from .source_analysis import draft_proposal
from .planning import Planning
from .to_compat.project_collaboration.model import Document
from .to_compat.project_design.diagrams import render_design
from .to_compat.project_generation.implementation import compile_implementation

MAX_ENTRY = 4 * 1024 * 1024
MAX_UPLOAD = 12 * 1024 * 1024
MAX_ANALYSIS = 100


class PackageError(ValueError):
    pass


class Workbook(BaseModel):
    model_config = ConfigDict(extra='forbid')

    source_version: int | None = Field(default=None, ge=1, le=2_147_483_648)
    document: Document = Field(default_factory=Document)
    analysis: list[SourceFile] = Field(default_factory=list, max_length=MAX_ANALYSIS)
    planning: Planning = Field(default_factory=Planning)

    @model_validator(mode='after')
    def unique_paths(self):
        if len({report.path for report in self.analysis}) != len(self.analysis):
            raise ValueError('解析結果に同じパスが複数含まれています')
        return self


def decode_json(raw):
    try:
        return json.loads(raw.decode('utf-8-sig'))
    except (UnicodeError, ValueError, RecursionError) as error:
        raise PackageError('UTF-8のJSONを開けませんでした。') from error


def read_metadata(bundle, info):
    if info.file_size > MAX_ENTRY or info.flag_bits & 0x1:
        raise PackageError('暗号化されたデータや4 MiBを超えるJSONは読み込めません。')
    try:
        with bundle.open(info) as file:
            raw = file.read(MAX_ENTRY + 1)
    except (BadZipFile, RuntimeError, NotImplementedError, OSError) as error:
        raise PackageError('ZIP内の設計データを読み込めません。') from error
    if len(raw) > MAX_ENTRY:
        raise PackageError('ZIP内のJSONが4 MiBを超えています。')
    return decode_json(raw)


def zip_metadata(raw):
    try:
        bundle = ZipFile(BytesIO(raw))
    except BadZipFile as error:
        raise PackageError('ZIPとして開けませんでした。') from error
    with bundle:
        # Only read allowlisted metadata. Other entries are never extracted or executed.
        files = [info for info in bundle.infolist() if not info.is_dir()]
        proposals = [item for item in files if PurePosixPath(item.filename).name == 'proposal.json']
        if len(proposals) != 1:
            raise PackageError('ZIPに proposal.json が1つ必要です。')
        proposal_info = proposals[0]
        raw_path = proposal_info.filename
        if '\\' in raw_path or any(part in {'', '.', '..'} or ':' in part for part in raw_path.split('/')):
            raise PackageError('ZIP内の設計データのパスを確認してください。')
        data = read_metadata(bundle, proposal_info)
        def optional(name):
            path = str(PurePosixPath(raw_path).with_name(name))
            matches = [item for item in files if item.filename == path]
            if len(matches) > 1:
                raise PackageError(f'ZIPに {name} が複数あります。')
            return read_metadata(bundle, matches[0]) if matches else None

        return data, optional('analysis.json'), optional('planning.json')


def open_package(raw, as_zip):
    data, external, planning = zip_metadata(raw) if as_zip else (decode_json(raw), None, None)
    if not isinstance(data, dict):
        raise PackageError('企画書JSONの形式が正しくありません。')
    if 'document' in data:
        snapshot = data['document']
        version = data.get('source_version', data.get('version'))
        observations = external if external is not None else data.get('analysis')
        if planning is None:
            planning = data.get('planning')
    elif isinstance(data.get('proposal'), dict):
        snapshot, version, observations = data, None, external
    else:
        raise PackageError('To形式の企画書JSON、または生成ZIPを選択してください。')
    if isinstance(observations, dict):
        observations = observations.get('files')
        if observations is None:
            raise PackageError('解析結果のファイル一覧がありません。')
    try:
        document = Document.model_validate(snapshot)
        # To can already carry its original three-language observations inside proposal.json.
        if observations is None:
            observations = [file.model_dump() for file in document.source_files]
        return Workbook(source_version=version, document=document, analysis=observations,
                        planning=Planning.model_validate(planning) if planning is not None else Planning())
    except ValidationError as error:
        first = error.errors(include_input=False, include_url=False, include_context=False)[0]
        location = ' / '.join(map(str, first['loc']))
        raise PackageError(f'企画書データを確認してください（{location}: {first["msg"]}）。') from error


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def proposal_bytes(book):
    return json_bytes({
        'source_version': book.source_version,
        'document': book.document.model_dump(mode='json'),
    })


def all_findings(book):
    reports = {item.path: item for item in book.document.source_files}
    reports.update((item.path, item) for item in book.analysis)
    return list(reports.values())


def proposal_markdown(book):
    doc = book.document
    p = doc.proposal
    title = ' '.join(p.title.split()) or '企画書'
    sections = [f'# {title}']
    if book.source_version is not None:
        sections.append(f'取り込み元のTo保存版 v{book.source_version}')
    for label, text in (
        ('背景・概要', doc.overview), ('対象ユーザー', p.audience),
        ('目的・成功指標', p.goals), ('スコープ', p.scope), ('受け入れ条件', p.acceptance),
        ('ユースケースメモ', doc.usecases),
    ):
        if text.strip():
            sections.append(f'## {label}\n\n{text.strip()}')
    for case in doc.usecase_items:
        sections.append(f'## ユースケース · {" ".join(case.name.split())}')
        for label, text in [('アクター', case.actor), ('事前条件', case.precondition),
                            ('基本フロー', case.flow), ('例外フロー', case.exception)]:
            if text.strip():
                sections.append(f'**{label}**\n\n{text.strip()}')
    if doc.classes:
        sections.append('## 設計クラス\n\n' + '\n'.join(
            f'- {item.name}' + (f'（{item.source_ref}）' if item.source_ref else '') for item in doc.classes
        ))
    if doc.endpoints:
        sections.append('## API候補\n\n' + '\n'.join(f'- {item.method} {item.path}' for item in doc.endpoints))
    planning = book.planning.markdown()
    if (book.planning.has_content() or book.planning.theme != 'general') and planning not in doc.overview:
        sections.append(planning)
    if doc.source_draft.strip():
        sections.append('## 編集済みの下書き\n\n' + doc.source_draft.strip())
    observations = all_findings(book)
    if observations:
        sections.append(f'## ソースからの観測\n\n{len(observations)}ファイル。根拠は同梱の `SOURCE_ANALYSIS.md` を参照。')
    return '\n\n'.join(sections) + '\n'


def analysis_markdown(book):
    return draft_proposal(all_findings(book), book.document.proposal.title)


def design_diagrams(book):
    # Extended languages share the observations' shape, but remain outside To's saved document.
    annotated = book.document.model_copy(update={'source_files': all_findings(book)})
    return render_design(annotated, compile_implementation(book.document))


def planning_markdown(book):
    return book.planning.markdown() + '\n'


def export_archive(book):
    files = {
        'proposal.json': proposal_bytes(book),
        'analysis.json': json_bytes({'files': [item.model_dump(mode='json') for item in book.analysis]}),
        'planning.json': json_bytes(book.planning.model_dump(mode='json')),
    }
    if any(len(content) > MAX_ENTRY for content in files.values()):
        raise PackageError('再読み込み用のJSONが4 MiBを超えています。解析対象を減らしてください。')
    data = BytesIO()
    with ZipFile(data, 'w', compression=ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr('PROPOSAL.md', proposal_markdown(book))
        archive.writestr('SOURCE_ANALYSIS.md', analysis_markdown(book))
        archive.writestr('PLANNING.md', planning_markdown(book))
        for diagram in design_diagrams(book):
            archive.writestr(f'design/{diagram.id}.svg', diagram.svg)
    return data.getvalue()
