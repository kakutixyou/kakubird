const $ = id => document.getElementById(id);
const STORAGE = 'proposal-studio:workbook:v1';
const analysisKinds = new Set(['class', 'struct', 'interface', 'enum', 'trait']);
const methods = new Set(['GET', 'POST', 'PUT', 'PATCH', 'DELETE']);
const roles = { unassigned: '未分類', boundary: 'バウンダリ', entity: 'エンティティ', control: 'コントロール' };
const layers = { unassigned: '未分類', application: 'アプリケーション', domain: 'ドメイン', infrastructure: 'インフラ' };
let config;
let workbook;
let dirty = false;
let busy = false;
let diagrams = [];
let diagramUrl = null;

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function button(text, callback) {
  const item = element('button', text);
  item.type = 'button';
  item.onclick = callback;
  return item;
}

function status(text = '', error = false) {
  $('status').textContent = text;
  $('status').dataset.error = error;
  $('status').hidden = !text;
}

function sync() {
  for (const item of document.querySelectorAll('.bar button, #nav button')) item.disabled = busy || !workbook;
  $('work').disabled = busy || !workbook;
  if (!workbook) return;
  $('save').disabled = busy || !dirty;
  $('project-title').textContent = workbook.document.proposal.title || '名称未設定';
  const version = workbook.source_version === null ? '新規企画書' : `取り込み元 · To v${workbook.source_version}`;
  $('project-version').textContent = version + (dirty ? ' · 未保存' : '');
  document.title = (workbook.document.proposal.title || '企画書') + ' · 企画書スタジオ';
}

function change() {
  dirty = true;
  if (diagrams.length) clearDiagrams();
  sync();
}

function run(action) {
  return async () => {
    if (busy) return;
    busy = true;
    sync();
    try {
      await action();
    } catch (error) {
      status(error.message || '操作に失敗しました。', true);
    } finally {
      busy = false;
      sync();
    }
  };
}

async function request(path, payload, type = 'application/json') {
  const options = payload === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': type },
    body: type === 'application/json' && !(payload instanceof Blob) ? JSON.stringify(payload) : payload,
  };
  const response = await fetch(new URL(`./api/${path}`, document.baseURI), options);
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw Error(typeof result?.detail === 'string' ? result.detail : `処理に失敗しました（${response.status}）。`);
  }
  return response;
}

function download(content, filename) {
  const url = URL.createObjectURL(content);
  const anchor = element('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function showPanel(name) {
  for (const view of document.querySelectorAll('[data-view]')) view.hidden = view.id !== `panel-${name}`;
  for (const tab of $('nav').querySelectorAll('button')) {
    if (tab.dataset.panel === name) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
  window.scrollTo(0, 0);
}

function currentField(path) {
  const [key, member] = path.split('.');
  return member ? [workbook.document[key], member] : [workbook.document, key];
}

function readableId(prefix) {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return prefix + Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

function renderUsecases() {
  const parent = $('usecases');
  const cards = workbook.document.usecase_items.map(usecase => {
    const card = element('section', undefined, 'card grid');
    for (const [key, caption, maxLength, long] of [
      ['name', 'ユースケース名', 100], ['actor', 'アクター', 100],
      ['precondition', '事前条件', 1000, true], ['flow', '基本フロー', 4000, true],
      ['exception', '例外フロー', 2000, true],
    ]) {
      const label = element('label', caption);
      const control = element(long ? 'textarea' : 'input');
      control.maxLength = maxLength;
      if (long) control.rows = 3;
      control.value = usecase[key];
      control.oninput = () => { usecase[key] = control.value; change(); };
      label.append(control);
      card.append(label);
    }
    const actions = element('div', undefined, 'actions wide');
    if (usecase.workflow.length) actions.append(element('p', `業務フロー ${usecase.workflow.length} ステップを保持`, 'caption'));
    actions.append(button('ユースケース削除', () => {
      if (!confirm('このユースケースと対応表の紐づけを削除しますか？')) return;
      workbook.document.usecase_items = workbook.document.usecase_items.filter(item => item !== usecase);
      workbook.document.traces = workbook.document.traces.filter(link => link.usecase_id !== usecase.id);
      renderUsecases();
      renderDesign();
      change();
    }));
    card.append(actions);
    return card;
  });
  parent.replaceChildren(...(cards.length ? cards : [element('p', 'ユースケースはまだありません。', 'empty')]));
  $('add-usecase').disabled = workbook.document.usecase_items.length >= 40;
}

function empty(message) {
  return element('p', message, 'empty');
}

function renderDesign() {
  const doc = workbook.document;
  const classes = doc.classes.map(item => {
    const row = element('div', undefined, 'stack');
    row.append(element('strong', item.name));
    row.append(element('p', [layers[item.layer], roles[item.role], item.source_ref].filter(Boolean).join(' · '), 'token'));
    if (item.attributes.length) row.append(element('p', item.attributes.join('、'), 'caption'));
    return row;
  });
  const endpoints = doc.endpoints.map(item => element('p', `${item.method} ${item.path}`, 'token'));
  $('classes').replaceChildren(...(classes.length ? classes : [empty('採用した設計クラスはありません。')]));
  $('endpoints').replaceChildren(...(endpoints.length ? endpoints : [empty('採用したAPI候補はありません。')]));
  const summaries = [
    ['設計画面', doc.screens.length], ['クラス関連', doc.relationships.length],
    ['ユースケースとの紐づけ', doc.traces.length],
    ['業務フロー', doc.usecase_items.filter(item => item.workflow.length).length],
    ['ハードウェア機器', doc.hardware.devices.length], ['タイミング信号', doc.timing.length],
  ];
  $('design-summary').replaceChildren(...summaries.map(([label, count]) => element('p', `${label} · ${count} 件`)));
}

function clearDiagrams() {
  if (diagramUrl) URL.revokeObjectURL(diagramUrl);
  diagramUrl = null;
  diagrams = [];
  $('design-kind').disabled = true;
  $('design-kind').replaceChildren();
  $('preview-diagram').replaceChildren();
}

function showDiagram() {
  if (diagramUrl) URL.revokeObjectURL(diagramUrl);
  const item = diagrams.find(diagram => diagram.id === $('design-kind').value);
  const blob = new Blob([item.svg], { type: 'image/svg+xml;charset=utf-8' });
  diagramUrl = URL.createObjectURL(blob);
  const image = element('img');
  image.alt = item.title;
  image.src = diagramUrl;
  const canvas = element('div', undefined, 'diagram-canvas');
  canvas.append(image);
  $('preview-diagram').replaceChildren(element('p', item.note, 'caption'), canvas,
    button('図をSVGで保存', () => download(blob, `${item.id}.svg`)));
}

$('design-kind').onchange = showDiagram;
$('load-design').onclick = run(async () => {
  diagrams = await (await request('design', workbook)).json();
  $('design-kind').replaceChildren(...diagrams.map(item => new Option(item.title, item.id)));
  $('design-kind').disabled = false;
  showDiagram();
});

function typeCandidate(report, finding) {
  const name = finding.name.slice(0, 100);
  const reference = `${report.path}:${finding.line}`;
  const entries = workbook.document.classes;
  if (!analysisKinds.has(finding.kind)) return null;
  const exists = entries.some(item => item.name === name
    && (item.source_ref === reference || item.source_ref.replace(/:\d+$/, '') === report.path));
  if (exists || entries.length >= 60) return null;
  return () => {
    const index = entries.length;
    entries.push({
      id: readableId('c_'), name, source_ref: reference, role: finding.role, layer: finding.layer,
      attributes: finding.members.filter(member => member.length <= 100).slice(0, 30),
      x: 20 + index % 4 * 190, y: 20 + Math.floor(index / 4) * 100,
    });
  };
}

function routeCandidate(finding) {
  if (finding.kind !== 'route') return null;
  const [method, path] = finding.name.split(' ');
  const endpoints = workbook.document.endpoints;
  if (!methods.has(method) || !/^\/[a-zA-Z0-9_/{}/.-]*$/.test(path || '')
      || endpoints.length >= 100 || endpoints.some(item => item.method === method && item.path === path)) return null;
  return () => {
    endpoints.push({ id: readableId('api_'), method, path, entity_id: null, transition: null });
  };
}

function renderFindings(openPath = '') {
  const parent = $('findings');
  const open = new Set([...parent.querySelectorAll('details[open]')].map(item => item.dataset.path));
  if (openPath) open.add(openPath);
  const language = $('language-filter').value;
  $('findings-count').textContent = `解析結果 · ${workbook.analysis.length} ファイル`;
  const reports = workbook.analysis.filter(item => !language || item.language === language);
  const cards = reports.map(report => {
    const card = element('details', undefined, 'card');
    card.dataset.path = report.path;
    card.open = open.has(report.path);
    card.append(element('summary', `${report.path} · ${report.language} · ${report.findings.length} 件`));
    for (const notice of report.diagnostics) card.append(element('p', notice, 'caption'));
    if (report.imports.length) card.append(element('p', 'インポート: ' + report.imports.join('、'), 'caption'));
    const list = element('ul', undefined, 'finding-list');
    for (const item of report.findings) {
      const row = element('li');
      const actions = element('div', undefined, 'finding-actions');
      const summary = `${item.kind} ${item.name}${item.kind === 'function' ? item.signature : ''}`;
      actions.append(element('strong', summary));
      const adoptType = typeCandidate(report, item);
      const adoptRoute = routeCandidate(item);
      if (adoptType || adoptRoute) actions.append(button(adoptType ? '設計クラスに追加' : 'API候補に追加', () => {
        (adoptType || adoptRoute)();
        renderFindings(report.path);
        renderDesign();
        change();
      }));
      row.append(actions);
      const metadata = [`${report.path}:${item.line}`, layers[item.layer], roles[item.role], item.reason];
      if (item.references.length) metadata.push('参照する型: ' + item.references.join('、'));
      if (item.members.length) metadata.push('属性: ' + item.members.join('、'));
      row.append(element('p', metadata.filter(Boolean).join(' · '), 'caption'));
      list.append(row);
    }
    card.append(list, button('解析結果を取り除く', () => {
      workbook.analysis = workbook.analysis.filter(item => item !== report);
      renderFindings();
      change();
    }));
    return card;
  });
  parent.replaceChildren(...(cards.length ? cards : [empty('表示する解析結果はありません。')]));
}

function apply(book, modified) {
  workbook = book;
  clearDiagrams();
  workbook.planning ??= structuredClone(config.workbook.planning);
  dirty = modified;
  for (const field of document.querySelectorAll('[data-field]')) {
    const [target, key] = currentField(field.dataset.field);
    field.value = target[key];
  }
  $('source-draft').value = workbook.document.source_draft;
  $('language-filter').value = '';
  $('sources').value = '';
  $('directory').value = '';
  renderUsecases();
  renderFindings();
  renderDesign();
  renderPlanning();
  showPanel('proposal');
  sync();
}

function renderPlanning() {
  const planning = workbook.planning;
  $('planning-theme').value = planning.theme;
  const fields = config.planning.fields.map(field => {
    const label = element('label', field.label);
    const help = element('span', field.hints[planning.theme], 'caption');
    const textarea = element('textarea');
    textarea.id = `planning-${field.key}`;
    textarea.rows = 3;
    textarea.maxLength = 1600;
    textarea.setAttribute('aria-label', field.label);
    textarea.value = planning[field.key];
    textarea.oninput = () => { planning[field.key] = textarea.value; change(); };
    label.append(help, textarea);
    return label;
  });
  $('planning-fields').replaceChildren(...fields);
}

$('planning-theme').onchange = () => {
  workbook.planning.theme = $('planning-theme').value;
  renderPlanning();
  change();
};

$('planning-to-overview').onclick = run(async () => {
  if (!config.planning.fields.some(item => workbook.planning[item.key].trim())) {
    throw Error('企画書に反映する前提や運用の内容を入力してください。');
  }
  const markdown = await (await request('export/PLANNING.md', workbook)).text();
  const begin = '<!-- studio-planning:start -->';
  const end = '<!-- studio-planning:end -->';
  const original = workbook.document.overview;
  const start = original.indexOf(begin);
  const stop = start < 0 ? -1 : original.indexOf(end, start + begin.length);
  const block = `${begin}\n${markdown.trim()}\n${end}`;
  const updated = stop < 0 ? [original.trimEnd(), block].filter(Boolean).join('\n\n')
    : original.slice(0, start) + block + original.slice(stop + end.length);
  if (updated.length > 20_000) throw Error('Toの背景・概要は2万文字までです。運用Markdownを個別に出力してください。');
  workbook.document.overview = updated;
  document.querySelector('[data-field="overview"]').value = updated;
  change();
  status('前提・異常時・運用を企画書の背景・概要に反映しました。To用JSONにも含まれます。');
});

function checkReplace() {
  return !dirty || confirm('未保存の企画書を置き換えますか？');
}

async function analyze(selection) {
  const files = Array.from(selection).filter(file => {
    const extension = /\.[^.]+$/.exec(file.name)?.[0].toLowerCase();
    return Object.hasOwn(config.languages, extension);
  });
  if (!files.length) throw Error('対応するソースファイルを選択してください。');
  const eligible = files.filter(file => file.size <= config.file_limit);
  if (!eligible.length) throw Error('64 KiB以下のソースファイルを選択してください。');
  const path = file => file.webkitRelativePath || file.name;
  const unique = new Set(eligible.map(path));
  if (unique.size !== eligible.length) throw Error('同名のファイルはフォルダーから選ぶと個別に解析できます。');
  const reports = new Map(workbook.analysis.map(report => [report.path, report]));
  if (new Set([...reports.keys(), ...unique]).size > config.analysis_limit) {
    throw Error(`1つの企画書につき${config.analysis_limit}ファイルまで解析結果を保存できます。`);
  }
  let batch = [];
  let bytes = 0;
  async function flush() {
    if (!batch.length) return;
    const result = await (await request('analyze', { files: batch })).json();
    for (const report of result) reports.set(report.path, report);
    batch = [];
    bytes = 0;
  }
  for (const file of eligible) {
    const record = { path: path(file), content: await file.text() };
    const size = new TextEncoder().encode(JSON.stringify(record)).length + 1;
    if (size > 260_000) throw Error(`${record.path} のコードを小さいファイルに分けてください。`);
    if (batch.length >= config.source_batch_limit || bytes + size > 260_000) await flush();
    batch.push(record);
    bytes += size;
  }
  await flush();
  workbook.analysis = [...reports.values()];
  renderFindings();
  change();
  const skipped = files.length - eligible.length;
  status(`${eligible.length} ファイルを解析しました。${skipped ? `サイズ上限を超えた ${skipped} 件は省略しました。` : ''}`);
}

for (const field of document.querySelectorAll('[data-field]')) {
  field.oninput = () => {
    const [target, key] = currentField(field.dataset.field);
    target[key] = field.value;
    change();
  };
}
for (const tab of $('nav').querySelectorAll('button')) tab.onclick = () => showPanel(tab.dataset.panel);
$('new').onclick = () => {
  if (!checkReplace()) return;
  apply(structuredClone(config.workbook), true);
  status('新しい企画書を開きました。');
};
$('open').onclick = () => $('package').click();
$('package').onchange = run(async () => {
  const file = $('package').files[0];
  $('package').value = '';
  if (!file || !checkReplace()) return;
  const extension = /\.(zip|json)$/i.exec(file.name)?.[1]?.toLowerCase();
  if (!extension) throw Error('ZIPまたはJSONを選択してください。');
  if (file.size > config.upload_limit) throw Error('12 MiB以内のファイルを選択してください。');
  const type = extension === 'zip' ? 'application/zip' : 'application/json';
  apply(await (await request('open', file, type)).json(), true);
  status(`${file.name} を開きました。`);
});
$('save').onclick = () => {
  try {
    localStorage.setItem(STORAGE, JSON.stringify(workbook));
    dirty = false;
    sync();
    status('このブラウザーに保存しました。');
  } catch {
    status('ブラウザーに保存できませんでした。ZIP出力で控えを保存してください。', true);
  }
};
$('add-usecase').onclick = () => {
  workbook.document.usecase_items.push({
    id: readableId('uc_'), name: '新しいユースケース', actor: '利用者',
    precondition: '', flow: '', exception: '', workflow: [],
  });
  renderUsecases();
  renderDesign();
  change();
  $('usecases').lastElementChild.querySelector('input').focus();
};
$('language-filter').onchange = () => renderFindings();
$('analyze-files').onclick = run(async () => analyze($('sources').files));
$('analyze-directory').onclick = run(async () => analyze($('directory').files));
$('source-draft').oninput = () => { workbook.document.source_draft = $('source-draft').value; change(); };
$('create-draft').onclick = run(async () => {
  if (workbook.document.source_draft && !confirm('現在の編集用下書きを作り直しますか？')) return;
  const response = await request('export/SOURCE_ANALYSIS.md', workbook);
  const text = await response.text();
  if (text.length > 300_000) throw Error('用意できた下書きが編集欄の上限を超えています。解析Markdownをダウンロードしてください。');
  $('source-draft').value = text;
  workbook.document.source_draft = text;
  change();
  status('下書きを作成しました。');
});

function exportFile(name) {
  return run(async () => {
    const response = await request(`export/${name}`, workbook);
    download(await response.blob(), name);
    status(`${name} を出力しました。`);
  });
}
for (const control of document.querySelectorAll('[data-export]')) control.onclick = exportFile(control.dataset.export);
$('export-zip').onclick = exportFile('proposal-review.zip');
window.addEventListener('beforeunload', event => {
  if (dirty) event.preventDefault();
});

async function initialize() {
  config = await (await request('config')).json();
  const languages = [...new Set(Object.values(config.languages))];
  $('supported').textContent = languages.join(' / ');
  $('sources').accept = Object.keys(config.languages).join(',');
  $('language-filter').append(new Option('すべて', ''), ...languages.map(item => new Option(item, item)));
  $('planning-theme').append(...Object.entries(config.planning.themes).map(([key, label]) => new Option(label, key)));
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem(STORAGE));
  } catch {
    status('ブラウザーの保存内容を読み込めませんでした。', true);
  }
  apply(saved?.document && Array.isArray(saved.analysis) ? saved : structuredClone(config.workbook), false);
}

initialize().catch(error => status(error.message, true));
