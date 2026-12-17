import { actionButton, fillOptions, makeId } from '../traceability.js';

const layers = [['unassigned', '未分類'], ['application', 'アプリケーション'],
  ['domain', 'ドメイン'], ['infrastructure', 'インフラ']];
const roles = [['unassigned', '未分類'], ['boundary', 'バウンダリ'],
  ['entity', 'エンティティ'], ['control', 'コントロール']];
const hardwareKinds = [['client', '端末'], ['server', 'サーバー'], ['network', 'ネットワーク機器'],
  ['storage', 'ストレージ'], ['controller', '制御装置'], ['sensor', 'センサー'],
  ['actuator', 'アクチュエーター'], ['other', 'その他']];
const kinds = new Set(['class', 'struct', 'interface', 'enum', 'trait']);
const $ = id => document.getElementById(id);

function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function row() {
  const node = element('div');
  node.className = 'row';
  return node;
}

function label(text, control) {
  const node = element('label');
  node.append(text, control);
  control.dataset.write = '';
  return node;
}

function editValue(text, value, update, { type = 'text', maxLength = 100, max } = {}) {
  const input = element('input');
  input.type = type;
  if (type === 'number') {
    input.min = 0;
    input.max = max;
  } else input.maxLength = maxLength;
  input.value = value;
  input.oninput = () => update(type === 'number' ? Number(input.value) : input.value);
  return label(text, input);
}

function selectValue(text, options, value, update) {
  const select = element('select');
  fillOptions(select, options);
  select.value = value;
  select.onchange = () => update(select.value);
  return label(text, select);
}

export function classificationControls(node, onEdit) {
  return [
    selectValue('設計層', layers, node.layer || 'unassigned', value => {
      node.layer = value;
      onEdit();
    }),
    selectValue('クラスの役割', roles, node.role || 'unassigned', value => {
      node.role = value;
      onEdit();
    }),
  ];
}

function button(text, callback) {
  const control = element('button', text);
  control.type = 'button';
  control.onclick = callback;
  return control;
}

export function bindDesignWorkspace({ getState, onEdit, run, download, status, refreshClasses }) {
  let urls = [];
  let activeDiagram = '';
  let architectureStale = false;

  function documents() {
    return getState().document;
  }

  function clearDiagrams() {
    urls.forEach(URL.revokeObjectURL);
    urls = [];
    activeDiagram = '';
    architectureStale = false;
    $('design-previews').replaceChildren();
    $('design-notice').textContent = '';
  }

  function markStale() {
    if (!activeDiagram || architectureStale) return;
    architectureStale = true;
    $('design-notice').textContent = '設計が更新されました。プレビューを更新すると変更が反映されます。';
  }

  function presentation(result) {
    const select = $('design-kind');
    const previous = select.value;
    clearDiagrams();
    fillOptions(select, result.diagrams.map(item => [item.id, item.title]));
    if (result.diagrams.some(item => item.id === previous)) select.value = previous;
    function show() {
      urls.forEach(URL.revokeObjectURL);
      urls = [];
      const item = result.diagrams.find(diagram => diagram.id === select.value);
      activeDiagram = item.id;
      const blob = new Blob([item.svg], { type: 'image/svg+xml;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      urls.push(url);
      const image = element('img');
      image.src = url;
      image.alt = item.title;
      const preview = element('div');
      preview.className = 'architecture-canvas';
      preview.append(image);
      $('design-previews').replaceChildren(element('p', item.note), preview,
        button('図をSVGで保存', () => download(blob, `${item.id}.svg`)));
    }
    select.disabled = false;
    select.onchange = show;
    show();
    $('design-notice').textContent = result.version === undefined ? '編集中の設計図' : `保存版 v${result.version} の設計図`;
  }

  function dataRequest() {
    const state = getState();
    return state.role === 'editor' ? state.client.designDraft(state.document) : state.client.savedDesign();
  }

  function hardwareRows() {
    const hardware = documents().hardware;
    const entries = [];
    const connections = [];
    function update() {
      hardwareRows();
      onEdit();
    }
    for (const device of hardware.devices) {
      const group = row();
      group.append(
        editValue('機器名', device.name, value => {
          device.name = value;
          for (const [select, link, key] of selections) fillConnectionSelect(select, link[key]);
          onEdit();
        }),
        selectValue('機器の種類', hardwareKinds, device.kind, value => { device.kind = value; onEdit(); }),
        editValue('配置', device.location, value => { device.location = value; onEdit(); }),
        editValue('配置する処理', device.workload, value => { device.workload = value; onEdit(); }, { maxLength: 200 }),
        editValue('構成・容量の前提', device.requirements, value => { device.requirements = value; onEdit(); }, { maxLength: 600 }),
        actionButton('機器削除', () => {
          hardware.devices = hardware.devices.filter(item => item !== device);
          hardware.connections = hardware.connections.filter(link => link.source !== device.id && link.target !== device.id);
          update();
        }),
      );
      entries.push(group);
    }
    const selections = [];
    function fillConnectionSelect(select, value) {
      fillOptions(select, hardware.devices.map(item => [item.id, item.name]));
      select.value = value;
    }
    for (const link of hardware.connections) {
      const group = row();
      for (const [key, description] of [['source', '接続元'], ['target', '接続先']]) {
        const control = selectValue(description, hardware.devices.map(item => [item.id, item.name]), link[key],
          value => { link[key] = value; onEdit(); });
        selections.push([control.querySelector('select'), link, key]);
        group.append(control);
      }
      const bidirectional = element('input');
      bidirectional.type = 'checkbox';
      bidirectional.checked = link.bidirectional;
      bidirectional.onchange = () => { link.bidirectional = bidirectional.checked; onEdit(); };
      group.append(
        editValue('接続方式・プロトコル', link.interface, value => { link.interface = value; onEdit(); }),
        label('双方向', bidirectional),
        actionButton('接続削除', () => {
          hardware.connections = hardware.connections.filter(item => item !== link);
          update();
        }),
      );
      connections.push(group);
    }
    $('hardware-devices').replaceChildren(...entries);
    $('hardware-links').replaceChildren(...connections);
    $('add-device').hidden = hardware.devices.length >= 24;
    $('add-connection').hidden = hardware.devices.length < 2 || hardware.connections.length >= 60;
  }

  function timingRows() {
    const timing = documents().timing;
    const groups = [];
    function update() {
      timingRows();
      onEdit();
    }
    for (const signal of timing) {
      const card = element('section');
      card.className = 'architecture-group';
      const controls = row();
      controls.append(
        editValue('信号名', signal.name, value => { signal.name = value; onEdit(); }, { maxLength: 70 }),
        actionButton('信号削除', () => {
          documents().timing = timing.filter(item => item !== signal);
          update();
        }),
      );
      card.append(controls);
      signal.points.forEach((point, index) => {
        const pointRow = row();
        const time = index === 0 ? element('p', '開始 0 ms') : editValue(
          '変化時刻 (ms)', point.time_ms, value => { point.time_ms = value; onEdit(); },
          { type: 'number', max: 86_400_000 },
        );
        pointRow.append(time,
          editValue('値', point.value, value => { point.value = value; onEdit(); }, { maxLength: 40 }));
        if (index > 0) pointRow.append(actionButton('変化点削除', () => {
          signal.points = signal.points.filter(item => item !== point);
          update();
        }));
        card.append(pointRow);
      });
      const last = signal.points.at(-1);
      if (signal.points.length < 24 && (last?.time_ms ?? -1) < 86_400_000) {
        card.append(actionButton('変化点追加', () => {
          signal.points.push({
            time_ms: last ? Math.min(last.time_ms + 10, 86_400_000) : 0,
            value: last?.value === 'HIGH' ? 'LOW' : 'HIGH',
          });
          update();
        }));
      }
      groups.push(card);
    }
    $('timing-signals').replaceChildren(...groups);
    $('add-signal').hidden = timing.length >= 12;
  }

  function sourceRows() {
    const doc = documents();
    const cards = [];
    for (const file of doc.source_files) {
      const details = element('details');
      details.className = 'architecture-group';
      details.append(element('summary', `${file.path} · ${file.language} · ${file.findings.length} 件`));
      for (const notice of file.diagnostics) details.append(element('p', notice));
      if (file.imports.length) details.append(element('p', '参照: ' + file.imports.join('、')));
      const found = element('ul');
      found.className = 'compact-list';
      for (const item of file.findings) {
        const entry = element('li');
        const reference = `${file.path}:${item.line}`;
        entry.append(element('span', `${item.kind} ${item.name} · ${reference} · ${Object.fromEntries(layers)[item.layer]}`));
        if (item.reason) entry.append(element('small', ` · ${item.reason}`));
        if (item.references.length) entry.append(element('small', ` · 型の参照: ${item.references.join('、')}`));
        if (item.members.length) entry.append(element('small', ` · 属性: ${item.members.join('、')}`));
        if (kinds.has(item.kind) && !doc.classes.some(node => node.source_ref === reference && node.name === item.name)
            && doc.classes.length < 60) {
          entry.append(actionButton('この型を設計クラスに追加', () => {
            const n = doc.classes.length;
            doc.classes.push({
              id: makeId('c_'), name: item.name.slice(0, 100), attributes: item.members,
              layer: item.layer, role: item.role, source_ref: reference,
              x: 20 + n % 4 * 190, y: 20 + Math.floor(n / 4) * 100,
            });
            sourceRows();
            refreshClasses();
            onEdit();
          }));
        }
        found.append(entry);
      }
      details.append(found, actionButton('この解析結果を削除', () => {
        doc.source_files = doc.source_files.filter(item => item !== file);
        sourceRows();
        onEdit();
      }));
      cards.push(details);
    }
    $('source-results').replaceChildren(...cards);
  }

  async function analyze(selection) {
    const files = Array.from(selection);
    if (!files.length) throw Error('解析する .py、.rs、.kt を選択してください。');
    const supported = files.filter(file => /\.(py|rs|kt)$/i.test(file.name));
    if (!supported.length) throw Error('選択範囲に .py、.rs、.kt がありません。');
    const eligible = supported.filter(file => file.size <= 65_536);
    if (!eligible.length) throw Error('64 KiB以下のソースファイルを選択してください。');
    const paths = new Set(documents().source_files.map(file => file.path));
    for (const file of eligible) paths.add(file.webkitRelativePath || file.name);
    if (paths.size > 40) throw Error('解析結果は企画書に40ファイルまで保存できます。対象を絞ってください。');
    const merged = new Map(documents().source_files.map(file => [file.path, file]));
    let pending = [];
    let size = 0;
    async function collect() {
      if (!pending.length) return;
      const result = await getState().client.analyzeSources(pending);
      for (const file of result) merged.set(file.path, file);
      pending = [];
      size = 0;
    }
    for (const file of eligible) {
      if (pending.length >= 16 || size + file.size > 100_000) await collect();
      pending.push({ path: file.webkitRelativePath || file.name, content: await file.text() });
      size += file.size;
    }
    await collect();
    documents().source_files = [...merged.values()];
    sourceRows();
    onEdit();
    const skipped = supported.length - eligible.length;
    const message = `${eligible.length} ファイルを解析しました。${skipped ? ` サイズ上限を超えた ${skipped} 件は省略しました。` : ''}`;
    status(message + ' 保存すると企画書に解析結果が残ります。');
  }

  $('analyze-files').onclick = run(async () => analyze($('source-input').files));
  $('analyze-directory').onclick = run(async () => analyze($('directory-input').files));
  $('show-code-draft').onclick = run(async () => {
    $('code-draft').value = documents().source_draft || (await dataRequest()).draft;
    $('code-draft-box').hidden = false;
  });
  $('code-draft').oninput = () => {
    documents().source_draft = $('code-draft').value;
    onEdit();
  };
  $('refresh-code-draft').onclick = run(async () => {
    if (documents().source_draft && !confirm('編集済みの下書きを、最新の解析結果で置き換えますか？')) return;
    const result = await dataRequest();
    if (result.draft.length > 300_000) throw Error('解析結果が保存上限を超えています。下書きを表示してMarkdownを取得できます。');
    documents().source_draft = result.draft;
    $('code-draft').value = documents().source_draft;
    onEdit();
  });
  $('download-code-draft').onclick = () => download(
    new Blob([$('code-draft').value], { type: 'text/markdown;charset=utf-8' }), 'source-proposal.md',
  );
  $('refresh-design').onclick = run(async () => presentation(await dataRequest()));
  $('add-device').onclick = () => {
    documents().hardware.devices.push({ id: makeId('hw_'), name: '新しい機器', kind: 'server',
      location: '', workload: '', requirements: '' });
    hardwareRows();
    onEdit();
  };
  $('add-connection').onclick = () => {
    const { devices, connections } = documents().hardware;
    if (devices.length < 2) return;
    connections.push({ source: devices[0].id, target: devices[1].id, interface: 'Ethernet', bidirectional: true });
    hardwareRows();
    onEdit();
  };
  $('add-signal').onclick = () => {
    documents().timing.push({ name: '新しい信号', points: [{ time_ms: 0, value: 'LOW' }] });
    timingRows();
    onEdit();
  };

  return {
    markStale,
    show() {
      clearDiagrams();
      $('design-kind').replaceChildren();
      $('design-kind').disabled = true;
      $('code-draft-box').hidden = true;
      $('code-draft').value = '';
      $('source-input').value = '';
      $('directory-input').value = '';
      hardwareRows();
      timingRows();
      sourceRows();
    },
  };
}
