"""Connect a saved workspace proposal to the standalone ProjectBuildService."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from ..project_collaboration.model import Document
from ..project_design.diagrams import render_design
from ..project_design.source_analysis import draft_proposal
from .BuildPlan import BuildFile, BuildPlan
from .GeneratedFile import GeneratedFile
from .ProjectBuildService import ProjectBuildService
from .implementation import compile_implementation

BUILD_GENERATION = 3
SCAFFOLD = Path(__file__).with_name('scaffold')
WORKFLOW_ASSET = Path(__file__).parents[3] / 'share_assets/project/project_workflow.js'
FILES = (
    BuildFile('README.md', 'documentation'), BuildFile('PROPOSAL.md', 'documentation'),
    BuildFile('proposal.json', 'data'), BuildFile('requirements.txt', 'config'),
    BuildFile('app.py', 'entry', dependencies=['proposal.json', 'implementation.json', 'business.py']),
    BuildFile('implementation.json', 'data'), BuildFile('business.py', 'api'),
    BuildFile('index.html', 'html', dependencies=['style.css', 'script.js']),
    BuildFile('style.css', 'style'), BuildFile('script.js', 'script'), BuildFile('business.js', 'script'),
    BuildFile('workflow.js', 'script'),
)


class ProposalBuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class ProposalArchive:
    filename: str
    file_count: int
    content: bytes
    api_count: int
    issues: list[dict]


def proposal_markdown(document: Document) -> str:
    proposal = document.proposal
    title = ' '.join(proposal.title.split()) or '企画書'
    blocks = [f'# {title}']
    for heading, content in (
        ('背景・概要', document.overview), ('対象ユーザー', proposal.audience),
        ('目的・成功指標', proposal.goals), ('スコープ', proposal.scope),
        ('受け入れ条件', proposal.acceptance), ('ユースケースメモ', document.usecases),
    ):
        if content.strip():
            blocks.append(f'## {heading}\n\n{content.strip()}')
    if document.usecase_items:
        blocks.append('## ユースケース')
    for case in document.usecase_items:
        title = ' '.join(case.name.split())
        blocks.append(f'### {title}')
        for label, value in (
            ('アクター', case.actor), ('事前条件', case.precondition),
            ('基本フロー', case.flow), ('例外フロー', case.exception),
        ):
            if value.strip():
                blocks.append(f'**{label}**\n\n{value.strip()}')
    return '\n\n'.join(blocks) + '\n'


class ProposalPlanner:
    def plan(self, project_context, use_ai):
        return BuildPlan(
            project_name=project_context['project_name'],
            description=project_context['description'],
            framework='html',
            backend='FastAPI',
            database='SQLite',
            files=[BuildFile.from_dict(item.to_dict()) for item in FILES]
            + [BuildFile(name, 'documentation') for name in project_context['design_files']],
        )


class ProposalFileGenerator:
    def generate_project(self, plan, project_context, use_ai):
        dynamic = {
            **project_context['design_files'],
            'PROPOSAL.md': project_context['markdown'],
            'workflow.js': WORKFLOW_ASSET.read_text(encoding='utf-8'),
            'proposal.json': json.dumps(project_context['snapshot'], ensure_ascii=False, indent=2) + '\n',
            'implementation.json': json.dumps(project_context['implementation'], ensure_ascii=False, indent=2) + '\n',
        }
        return [
            GeneratedFile(file.path, dynamic[file.path] if file.path in dynamic
                          else (SCAFFOLD / file.path).read_text(encoding='utf-8'))
            for file in plan.files
        ]


def build_proposal(pid: str, version: int, document: Document) -> ProposalArchive:
    slug = re.sub(r'[^a-z0-9_-]+', '-', pid.lower()).strip('_-')[:48] or 'workspace'
    name = f'proposal-{slug}-v{version}-app'
    implementation = compile_implementation(document)
    design_files = {f'design/{diagram.id}.svg': diagram.svg for diagram in render_design(document, implementation)}
    design_files['design/source-proposal.md'] = draft_proposal(document.source_files, document.proposal.title)
    if document.source_draft.strip():
        design_files['design/source-proposal-edited.md'] = document.source_draft
    with TemporaryDirectory(prefix='proposal-build-') as temporary:
        staging = Path(temporary)
        zip_root = staging / 'archives'
        builder = ProjectBuildService(
            output_root=str(staging / 'projects'), zip_output_root=str(zip_root),
            enable_repair=False, enable_debug=False, project_planner=ProposalPlanner(),
            file_generator=ProposalFileGenerator(),
        )
        result = builder.build({
            'project_name': name,
            'description': document.overview,
            'target_user': document.proposal.audience,
            'purpose': document.proposal.goals,
            'markdown': proposal_markdown(document),
            'implementation': implementation,
            'design_files': design_files,
            'snapshot': {'source_version': version, 'document': document.model_dump(mode='json')},
        }, use_ai=False)
        if not result.success or not result.zip_path:
            raise ProposalBuildError(result.message or 'プロジェクトの生成に失敗しました')
        archive = Path(result.zip_path).resolve()
        if not archive.is_relative_to(zip_root) or not archive.is_file():
            raise ProposalBuildError('ZIPファイルが見つかりません')
        return ProposalArchive(
            f'{name}.zip', result.zip_files_added, archive.read_bytes(),
            sum(len(resource['operations']) for resource in implementation['resources']),
            implementation['issues'],
        )
