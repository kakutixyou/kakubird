import { workflowDiagram } from '../workflow.js';
import { actionButton, fillOptions, makeId } from '../traceability.js';

const lanes = [['customer', '顧客'], ['system', 'システム']];
const kinds = [['task', '処理'], ['retry', '繰り返し目印'], ['decision', '判定'], ['end', '終了']];
const MAX_STEPS = 24;

function loginExample() {
  const values = [
    ['customer', 'task', 'システムにアクセス'],
    ['system', 'task', 'ログイン画面を表示'],
    ['customer', 'retry', '繰り返し開始'],
    ['customer', 'task', '情報が自動で入力される'],
    ['system', 'task', '情報を受け取る'],
    ['system', 'task', '認証'],
    ['system', 'decision', '認証結果'],
    ['system', 'end', 'OK'],
  ];
  const ids = values.map(() => makeId('step_'));
  return values.map(([lane, kind, label], i) => ({
    id: ids[i], lane, kind, label, next_id: ids[i + 1] ?? null,
    failure_id: kind === 'decision' ? ids[2] : null,
  }));
}

function labelControl(label, control) {
  const wrapper = document.createElement('label');
  wrapper.append(label, control);
  control.dataset.write = '';
  return wrapper;
}

export function workflowEditor(usecase, onEdit, download) {
  const root = document.createElement('details');
  root.className = 'workflow-editor wide';
  const summary = document.createElement('summary');
  summary.textContent = '業務フロー図';
  const canvas = document.createElement('div');
  canvas.className = 'workflow-canvas';
  const rows = document.createElement('div');
  rows.className = 'stack';
  const toolbar = document.createElement('div');
  toolbar.className = 'toolbar';
  const preset = actionButton('ログイン例を挿入', () => {
    usecase.workflow = loginExample();
    update();
  });
  const add = actionButton('ステップ追加', () => {
    const steps = usecase.workflow;
    const id = makeId('step_');
    const previous = steps.at(-1);
    if (previous && ['task', 'retry'].includes(previous.kind) && !previous.next_id) previous.next_id = id;
    steps.push({ id, label: '新しい処理', lane: 'customer', kind: 'task', next_id: null, failure_id: null });
    update();
    rows.lastElementChild.querySelector('input').focus();
  });
  const saveSvg = document.createElement('button');
  saveSvg.type = 'button';
  saveSvg.textContent = 'SVGをダウンロード';
  saveSvg.onclick = () => {
    const svg = canvas.querySelector('svg');
    const markup = new XMLSerializer().serializeToString(svg);
    download(new Blob([markup], { type: 'image/svg+xml;charset=utf-8' }), `${usecase.id}-workflow.svg`);
  };
  toolbar.append(preset, add, saveSvg);
  root.append(summary, toolbar, canvas, rows);
  usecase.workflow ??= [];

  function draw() {
    const steps = usecase.workflow;
    if (!steps.length) {
      const hint = document.createElement('p');
      hint.className = 'empty';
      hint.textContent = 'ステップを追加するか、ログイン例から始めてください。';
      canvas.replaceChildren(hint);
      return;
    }
    canvas.replaceChildren(workflowDiagram(steps, usecase.id, `${usecase.name}の業務フロー`));
  }

  function editChoice(row, name, options, initial, change) {
    const select = document.createElement('select');
    fillOptions(select, options);
    select.value = initial;
    select.onchange = () => change(select.value);
    row.append(labelControl(name, select));
    return select;
  }

  function render() {
    const steps = usecase.workflow;
    const choices = [];
    preset.hidden = steps.length > 0;
    add.hidden = steps.length >= MAX_STEPS;
    saveSvg.hidden = steps.length === 0;
    rows.replaceChildren();
    function refreshChoices() {
      for (const [select, step, key] of choices) {
        fillOptions(select, [['', '接続なし'], ...steps.filter(target => target.id !== step.id)
          .map(target => [target.id, target.label])]);
        select.value = step[key] ?? '';
      }
    }
    for (const step of steps) {
      const row = document.createElement('div');
      row.className = 'row workflow-step';
      const input = document.createElement('input');
      input.maxLength = 80;
      input.value = step.label;
      input.oninput = () => {
        step.label = input.value;
        refreshChoices();
        draw();
        onEdit();
      };
      row.append(labelControl('処理名', input));
      editChoice(row, '担当', lanes, step.lane, value => {
        step.lane = value;
        draw();
        onEdit();
      });
      editChoice(row, '種類', kinds, step.kind, value => {
        step.kind = value;
        if (value !== 'decision') step.failure_id = null;
        if (value === 'end') step.next_id = null;
        update();
      });
      const links = step.kind === 'end' ? [] : [['next_id', step.kind === 'decision' ? '成功時' : '次の処理']];
      if (step.kind === 'decision') links.push(['failure_id', '失敗時']);
      for (const [key, label] of links) {
        const select = editChoice(row, label, [], '', value => {
          step[key] = value || null;
          draw();
          onEdit();
        });
        choices.push([select, step, key]);
      }
      row.append(actionButton('ステップ削除', () => {
        usecase.workflow = steps.filter(item => item !== step);
        for (const item of usecase.workflow) {
          if (item.next_id === step.id) item.next_id = null;
          if (item.failure_id === step.id) item.failure_id = null;
        }
        update();
      }));
      rows.append(row);
    }
    refreshChoices();
    draw();
  }

  function update() {
    render();
    onEdit();
  }

  render();
  return root;
}
