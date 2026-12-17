import { bindDesignWorkspace, classificationControls } from './designs/design_workspace.js';
import { workflowEditor } from './editors/workflow_editor.js';
import { connectProject, createProject, workspaceSettings } from './api/project_api.js';
import { bindProposal, proposalMarkdown } from './editors/proposal_editor.js';
import { actionButton, bindTraceability, fillOptions, makeId } from './traceability.js';

const $ = id => document.getElementById(id);
const state = {
  projectId: null,
  client: null,
  document: null,
  version: 0,
  role: '',
  dirty: false,
  busy: false,
  builds: [],
  buildGeneration: 3,
};

const proposal = bindProposal($('proposal-fields'), change);
const trace = bindTraceability($('tracepanel'), change);
const design = bindDesignWorkspace({
  getState: () => state, onEdit: change, run, download, status,
  refreshClasses: () => { renderClasses(); trace.refresh(); },
});

function status(message = '', kind = '') {
  const element = $('status');
  element.textContent = message;
  element.dataset.kind = kind;
  element.hidden = !message;
}

function syncControls() {
  const open = Boolean(state.document);
  const readOnly = state.role !== 'editor';
  $('welcome').hidden = open;
  $('workspace').hidden = !open;
  $('top-actions').hidden = !open;
  $('editor').disabled = !open || state.busy;
  $('save').hidden = readOnly;
  $('save').disabled = readOnly || !state.dirty || state.busy;
  $('disconnect').disabled = state.busy;
  for (const button of $('navigation').querySelectorAll('button')) button.disabled = state.busy;
  for (const input of $('welcome').querySelectorAll('input, button')) input.disabled = state.busy;
  for (const control of $('editor').querySelectorAll('[data-write]')) control.disabled = readOnly;
  proposal.setReadOnly(readOnly);
  trace.setReadOnly(readOnly);
  if (!open) return;
  const generated = state.builds.some(build => build.version === state.version && build.generation === state.buildGeneration);
  $('generate-build').hidden = readOnly;
  $('generate-build').disabled = state.busy || readOnly || state.dirty || generated;
  $('build-source').textContent = readOnly ? `閲覧 · 保存版 v${state.version}`
    : state.dirty ? '編集中の変更を保存すると、その内容で生成できます。'
    : generated ? `保存版 v${state.version} のZIPをダウンロードできます。`
    : `生成対象 · 保存版 v${state.version}`;
  $('project-name').textContent = state.document.proposal.title || '名称未設定';
  $('document-state').textContent = state.dirty ? `未保存 · v${state.version}`
    : `v${state.version} · ${readOnly ? '閲覧' : '編集'}`;
}

function change() {
  state.dirty = true;
  design.markStale();
  syncControls();
  if ($('reviewresult').childElementCount) {
    $('reviewresult').replaceChildren(textBlock('編集後の設計をチェックできます。'));
  }
}

function run(action) {
  return async event => {
    event?.preventDefault();
    if (state.busy) return;
    state.busy = true;
    syncControls();
    try {
      await action();
    } catch (error) {
      status(error.message || '処理に失敗しました', 'error');
    } finally {
      state.busy = false;
      syncControls();
    }
  };
}

function newPanel(name, focus = true) {
  for (const panel of $('editor').querySelectorAll('.panel')) panel.hidden = panel.id !== `panel-${name}`;
  for (const button of $('navigation').querySelectorAll('[data-panel]')) {
    if (button.dataset.panel === name) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  if (focus) {
    const heading = $(`panel-${name}`).querySelector('h1');
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

$('navigation').addEventListener('click', event => {
  const button = event.target.closest('[data-panel]');
  if (!button) return;
  newPanel(button.dataset.panel);
  if (button.dataset.panel === 'build') refreshBuilds();
});

function renderDocument(data) {
  Object.assign(state, { document: data.document, version: data.version, role: data.role, dirty: false });
  $('project-id').textContent = state.projectId;
  $('reviewresult').replaceChildren();
  $('log').replaceChildren();
  $('revision-view').replaceChildren();
  proposal.show(state.document);
  trace.show(state.document);
  renderUsecases();
  renderClasses();
  design.show();
  syncControls();
}

async function openProject(credentials, initial) {
  const client = connectProject(credentials);
  const data = initial ?? await client.load();
  Object.assign(state, { client, projectId: credentials.pid, builds: [] });
  renderBuilds();
  renderDocument(data);
  newPanel('proposal');
}

$('open-project').onsubmit = run(async () => {
  const pid = $('pid').value.trim();
  const token = $('token').value.trim();
  await openProject({ pid, token });
  $('token').value = '';
  status();
});
$('create-project').onsubmit = run(async () => {
  const result = await createProject({
    pid: $('new-pid').value.trim(),
    title: $('new-title').value,
    editor_name: $('editor-name').value,
  });
  await openProject(result, result);
  $('new-token').value = result.token;
  $('new-token-card').hidden = false;
  $('create-project').reset();
  status('プロジェクトを作成しました');
});

function hideToken() {
  $('new-token-card').hidden = true;
  $('new-token').value = '';
}
$('dismiss-token').onclick = hideToken;
$('copy-token').onclick = async () => {
  const input = $('new-token');
  try {
    await navigator.clipboard.writeText(input.value);
    status('編集トークンをコピーしました');
  } catch {
    input.focus();
    input.select();
    status('選択した編集トークンをコピーしてください');
  }
};

function discardChanges() {
  return !state.dirty || confirm('未保存の変更を破棄しますか？');
}
$('disconnect').onclick = () => {
  if (!discardChanges()) return;
  $('pid').value = state.projectId;
  Object.assign(state, { projectId: null, client: null, document: null, version: 0, role: '', dirty: false, builds: [] });
  hideToken();
  status();
  syncControls();
  $('token').focus();
};
$('reload').onclick = run(async () => {
  if (!discardChanges()) return;
  renderDocument(await state.client.load());
  status('最新版を読み込みました');
});
$('save').onclick = run(async () => {
  try {
    const result = await state.client.save(state.version, state.document);
    state.version = result.version;
    state.dirty = false;
    $('log').replaceChildren();
    $('revision-view').replaceChildren();
    status(`バージョン ${state.version} を保存しました`);
  } catch (error) {
    if (error.status !== 409) throw error;
    status('別の編集が先に保存されました。この下書きは画面に残っています。「レビュー・履歴」からJSONを保存し、最新版を取得できます。', 'error');
  }
});
window.addEventListener('beforeunload', event => {
  if (!state.dirty) return;
  event.preventDefault();
  event.returnValue = '';
});

function textBlock(message, className = '') {
  const element = document.createElement('p');
  element.className = className;
  element.textContent = message;
  return element;
}

function download(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function renderBuilds() {
  const root = $('build-results');
  if (!state.builds.length) {
    root.replaceChildren(textBlock('生成結果はまだありません。', 'empty'));
    return;
  }
  const list = document.createElement('ul');
  list.className = 'revision-list';
  for (const build of state.builds) {
    const row = document.createElement('li');
    const info = document.createElement('div');
    info.append(
      textBlock(`保存版 v${build.version} · ${build.file_count} ファイル`),
      textBlock(build.filename, 'metadata'),
    );
    if (build.generation >= 2) {
      info.append(textBlock(`動作するAPI ${build.api_count} 件 · 要確認 ${build.issues.length} 件`, 'metadata'));
      if (!build.api_count && !build.issues.length) {
        info.append(textBlock('業務画面を生成するには「設計・クラス図」でAPI候補を追加してください。'));
      }
    } else {
      info.append(textBlock('旧版のひな型', 'metadata'));
    }
    if (build.issues.length) {
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = '生成できなかったAPI候補';
      const messages = build.issues.map(issue => `${issue.method} ${issue.path} · ${issue.reason}`);
      details.append(summary, orderedList(messages));
      info.append(details);
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'ZIPをダウンロード';
    button.setAttribute('aria-label', `v${build.version} のZIPをダウンロード${build.generation === state.buildGeneration ? '' : `（生成方式 v${build.generation}）`}`);
    button.onclick = run(async () => {
      download(await state.client.downloadBuild(build.version, build.generation), build.filename);
    });
    row.append(info, button);
    list.append(row);
  }
  root.replaceChildren(list);
}

const refreshBuilds = run(async () => {
  state.builds = await state.client.builds();
  renderBuilds();
});

$('generate-build').onclick = run(async () => {
  status(`保存版 v${state.version} からプロジェクトを生成しています…`);
  const build = await state.client.generate(state.version);
  state.builds = [build, ...state.builds.filter(item => item.version !== build.version || item.generation !== build.generation)];
  renderBuilds();
  status(`保存版 v${build.version} のZIPを生成しました。`);
});

$('markdown').onclick = () => {
  const markdown = proposalMarkdown(state.document);
  download(new Blob([markdown], { type: 'text/markdown;charset=utf-8' }), `${state.projectId}-proposal.md`);
};
$('backup').onclick = () => download(new Blob([
  JSON.stringify({ version: state.version, document: state.document }, null, 2),
], { type: 'application/json' }), 'draft.json');
$('export').onclick = run(async () => download(await state.client.exportXmi(), 'project.xmi'));
$('xmiimport').onclick = run(async () => {
  const file = $('xmifile').files[0];
  if (!file || file.size > 262144) throw Error('262144バイト以内のXMIファイルを選択してください');
  const preview = await state.client.previewXmi(file);
  if (!confirm(`クラス ${preview.classes.length} 件、関連 ${preview.relationships.length} 件で、現在のクラス図を置き換えますか？`)) return;
  Object.assign(state.document, { classes: preview.classes, relationships: preview.relationships });
  change();
  trace.refresh();
  renderClasses();
  $('xmifile').value = '';
  status('クラス図を取り込みました。保存すると反映されます。');
});

function orderedList(lines) {
  const list = document.createElement('ul');
  list.className = 'compact-list';
  for (const line of lines) {
    const item = document.createElement('li');
    item.textContent = line;
    list.append(item);
  }
  return list;
}

function showReview(result, label) {
  const summary = `${label} · 設計対応カテゴリ ${result.linked_pairs}/${result.possible_pairs}`;
  $('reviewresult').replaceChildren(textBlock(summary),
    result.issues.length ? orderedList(result.issues.map(issue => issue.message))
      : textBlock('登録ルール上の指摘はありません。'));
}
$('reviewdraft').onclick = run(async () => showReview(await state.client.reviewDraft(state.document), '編集中の設計'));
$('reviewsaved').onclick = run(async () => {
  const result = await state.client.reviewSaved();
  showReview(result, `保存済み v${result.version}`);
});
function showRevision(revision) {
  const heading = document.createElement('h3');
  heading.textContent = `v${revision.version} · ${revision.actor} · ${revision.created} UTC`;
  const content = document.createElement('pre');
  const markdown = proposalMarkdown(revision.document);
  content.textContent = markdown;
  const exportButton = document.createElement('button');
  exportButton.type = 'button';
  exportButton.textContent = 'この版のMarkdownを出力';
  exportButton.onclick = () => download(new Blob([markdown], { type: 'text/markdown;charset=utf-8' }),
    `${state.projectId}-v${revision.version}.md`);
  $('revision-view').replaceChildren(heading, content, exportButton);
}

$('history').onclick = run(async () => {
  const revisions = await state.client.history();
  if (!revisions.length) {
    $('log').replaceChildren(textBlock('保存履歴はまだありません。'));
    return;
  }
  const history = document.createElement('ul');
  history.className = 'revision-list';
  for (const item of revisions) {
    const row = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = `v${item.version} の企画書を見る`;
    button.onclick = run(async () => showRevision(await state.client.revision(item.version)));
    row.append(textBlock(`v${item.version} · ${item.actor} · ${item.created} UTC`), button);
    history.append(row);
  }
  $('log').replaceChildren(history);
});

function field(labelText, value, { maxLength, multiline = false, update, numeric = false }) {
  const label = document.createElement('label');
  const input = document.createElement(multiline ? 'textarea' : 'input');
  if (multiline) input.rows = 3;
  if (numeric) {
    input.type = 'number';
    input.min = 0;
    input.max = 2000;
  }
  if (maxLength) input.maxLength = maxLength;
  input.value = value;
  input.dataset.write = '';
  input.oninput = () => {
    update(input.value);
    change();
  };
  label.append(labelText, input);
  return label;
}

function renderUsecases() {
  const rows = state.document.usecase_items.map(usecase => {
    const row = document.createElement('section');
    row.className = 'card form-grid';
    for (const [key, label, maxLength] of [
      ['name', 'ユースケース名', 100], ['actor', 'アクター', 100],
      ['precondition', '事前条件', 1000], ['flow', '基本フロー', 4000], ['exception', '例外フロー', 2000],
    ]) {
      row.append(field(label, usecase[key], {
        maxLength, multiline: maxLength > 100,
        update: value => {
          usecase[key] = value;
          drawUsecases();
          if (key === 'name') trace.refresh();
        },
      }));
    }
    row.append(workflowEditor(usecase, change, download));
    row.append(actionButton('ユースケース削除', () => {
      state.document.usecase_items = state.document.usecase_items.filter(item => item !== usecase);
      change();
      renderUsecases();
      trace.refresh();
    }));
    return row;
  });
  $('ucitems').replaceChildren(...(rows.length ? rows : [textBlock('ユースケースはまだありません。', 'empty')]));
  drawUsecases();
  syncControls();
}

$('ucadd').onclick = () => {
  if (state.document.usecase_items.length >= 40) return;
  state.document.usecase_items.push({
    id: makeId('uc_'), name: '新しいユースケース', actor: '利用者', precondition: '', flow: '', exception: '',
  });
  change();
  renderUsecases();
  trace.refresh();
  $('ucitems').lastElementChild.querySelector('input').focus();
};

function svg(tag, attributes, content = '') {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  element.textContent = content;
  return element;
}
function drawUsecases() {
  const diagram = $('ucdiagram');
  diagram.replaceChildren();
  const usecases = state.document.usecase_items;
  diagram.setAttribute('viewBox', `0 0 800 ${Math.max(90, usecases.length * 85 + 20)}`);
  for (const [index, usecase] of usecases.entries()) {
    const y = 52 + index * 85;
    diagram.append(
      svg('circle', { cx: 88, cy: y - 16, r: 9, fill: 'none', stroke: '#36554a' }),
      svg('path', { d: `M88 ${y - 7} v24 m-17 -17 h34 m-17 17 l-12 15 m12 -15 l12 15`, stroke: '#36554a', fill: 'none' }),
      svg('text', { x: 120, y: y + 5, fill: '#21352d' }, usecase.actor.slice(0, 18)),
      svg('line', { x1: 425, y1: y, x2: 470, y2: y, stroke: '#61796d' }),
      svg('ellipse', { cx: 625, cy: y, rx: 155, ry: 31, fill: '#deebdf', stroke: '#52836e' }),
      svg('text', { x: 625, y: y + 5, 'text-anchor': 'middle', fill: '#21352d' }, usecase.name.slice(0, 18)),
    );
  }
}

function classLabelOptions() {
  const items = state.document.classes.map(node => [node.id, node.name]);
  fillOptions($('source'), items);
  fillOptions($('target'), items);
}

function renderClasses() {
  const { classes, relationships } = state.document;
  classLabelOptions();
  const rows = classes.map(node => {
    const row = document.createElement('div');
    row.className = 'row';
    row.append(
      field('クラス名', node.name, {
        maxLength: 100, update: value => {
          node.name = value;
          classLabelOptions();
          renderClassLinks();
          trace.refresh();
          drawClasses();
        },
      }),
      field('属性（カンマ区切り）', node.attributes.join(', '), {
        update: value => {
          node.attributes = value.split(',').map(item => item.trim()).filter(Boolean);
          drawClasses();
        },
      }),
      ...classificationControls(node, change),
      ...['x', 'y'].map(axis => field(axis.toUpperCase(), node[axis], {
        numeric: true,
        update: value => {
          node[axis] = Math.min(2000, Math.max(0, Math.round(Number(value) || 0)));
          drawClasses();
        },
      })),
      actionButton('クラス削除', () => {
        state.document.classes = classes.filter(item => item !== node);
        state.document.relationships = relationships.filter(link => link.source !== node.id && link.target !== node.id);
        change();
        trace.refresh();
        renderClasses();
      }),
    );
    if (node.source_ref) row.append(textBlock(node.source_ref, 'metadata'));
    return row;
  });
  $('classes').replaceChildren(...rows);
  renderClassLinks();
  drawClasses();
  syncControls();
}

function renderClassLinks() {
  const { classes, relationships } = state.document;
  const names = new Map(classes.map(({ id, name }) => [id, name]));
  $('class-links').replaceChildren(...relationships.map(link => {
    const row = document.createElement('div');
    row.className = 'row';
    row.append(`${names.get(link.source)} → ${names.get(link.target)}`, actionButton('関連削除', () => {
      state.document.relationships = relationships.filter(item => item !== link);
      change();
      renderClasses();
    }));
    return row;
  }));
  syncControls();
}

function drawClasses() {
  const diagram = $('diagram');
  const { classes, relationships } = state.document;
  const nodes = new Map(classes.map(node => [node.id, node]));
  const height = node => Math.max(60, 36 + node.attributes.length * 17);
  const width = Math.max(560, ...classes.map(node => node.x + 200));
  const vertical = Math.max(140, ...classes.map(node => node.y + height(node) + 20));
  diagram.replaceChildren();
  diagram.setAttribute('viewBox', `0 0 ${width} ${vertical}`);
  for (const { source, target } of relationships) {
    const from = nodes.get(source);
    const to = nodes.get(target);
    diagram.append(svg('line', {
      x1: from.x + 90, y1: from.y + 30, x2: to.x + 90, y2: to.y + 30, stroke: '#61796d', 'stroke-width': 2,
    }));
  }
  for (const node of classes) {
    diagram.append(
      svg('rect', { x: node.x, y: node.y, width: 180, height: height(node), rx: 6, fill: '#deebdf', stroke: '#52836e' }),
      svg('text', { x: node.x + 8, y: node.y + 20, fill: '#21352d' }, node.name.slice(0, 11)),
    );
    for (const [index, attribute] of node.attributes.entries()) {
      diagram.append(svg('text', { x: node.x + 8, y: node.y + 40 + index * 17, 'font-size': 12 }, attribute.slice(0, 13)));
    }
  }
}

$('add').onclick = () => {
  const name = $('name').value.trim();
  const classes = state.document.classes;
  if (!name || classes.length >= 60) return;
  classes.push({ id: makeId('c_'), name, attributes: [], x: 20 + classes.length % 4 * 194,
    y: 20 + Math.floor(classes.length / 4) * 100 });
  $('name').value = '';
  change();
  renderClasses();
  trace.refresh();
};
$('link').onclick = () => {
  const source = $('source').value;
  const target = $('target').value;
  const links = state.document.relationships;
  if (!source || !target || source === target || links.length >= 120) return;
  if (links.some(link => link.source === source && link.target === target)) return;
  links.push({ source, target });
  change();
  renderClasses();
};

syncControls();
workspaceSettings().then(settings => {
  $('create-project').hidden = !settings.allow_create;
  state.buildGeneration = settings.build_generation || 3;
}).catch(() => status('ワークスペースの設定を取得できませんでした。', 'error'));
