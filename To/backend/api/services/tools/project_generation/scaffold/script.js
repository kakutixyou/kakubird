import { renderBusiness } from './business.js';
import { workflowDiagram } from './workflow.js';

const byId = id => document.getElementById(id);

function node(tag, text) {
  const result = document.createElement(tag);
  result.textContent = text;
  return result;
}

function renderPlan(plan) {
  const { document: proposal, source_version: version, completed } = plan;
  renderBusiness(plan.implementation);
  byId('title').textContent = proposal.proposal.title || 'プロジェクトの試作';
  byId('overview').textContent = proposal.overview;
  byId('revision').textContent = `企画書の保存版 v${version}`;
  const fields = [
    ['対象ユーザー', proposal.proposal.audience],
    ['目的・成功指標', proposal.proposal.goals],
    ['スコープ', proposal.proposal.scope],
    ['受け入れ条件', proposal.proposal.acceptance],
    ['ユースケースメモ', proposal.usecases],
  ];
  for (const [label, value] of fields) {
    if (value.trim()) byId('proposal').append(node('dt', label), node('dd', value));
  }
  byId('requirements').hidden = !byId('proposal').childElementCount;

  if (!proposal.usecase_items.length) {
    byId('checklist').append(node('p', '構造化ユースケースは登録されていません。'));
  }
  const completedIds = new Set(completed);
  for (const usecase of proposal.usecase_items) {
    const item = document.createElement('div');
    const label = document.createElement('label');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.checked = completedIds.has(usecase.id);
    checkbox.addEventListener('change', async () => {
      const done = checkbox.checked;
      checkbox.disabled = true;
      try {
        const result = await fetch(`/api/use-cases/${encodeURIComponent(usecase.id)}/completion`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ done }),
        });
        if (!result.ok) throw Error();
        byId('status').textContent = '進捗を保存しました。';
      } catch {
        checkbox.checked = !done;
        byId('status').textContent = '進捗を保存できませんでした。';
      } finally {
        checkbox.disabled = false;
      }
    });
    label.append(checkbox, node('span', usecase.name));
    const details = document.createElement('details');
    details.append(node('summary', 'ユースケースの詳細'));
    for (const [label, value] of [
      ['アクター', usecase.actor], ['事前条件', usecase.precondition],
      ['基本フロー', usecase.flow], ['例外フロー', usecase.exception],
    ]) {
      if (value.trim()) details.append(node('h3', label), node('p', value));
    }
    if (usecase.workflow?.length) {
      const diagram = document.createElement('details');
      const canvas = document.createElement('div');
      canvas.className = 'workflow-canvas';
      canvas.append(workflowDiagram(usecase.workflow, usecase.id, `${usecase.name}の業務フロー`));
      diagram.append(node('summary', '業務フロー図'), canvas);
      details.append(diagram);
    }
    item.append(label, details);
    byId('checklist').append(item);
  }

  for (const [title, values] of [
    ['画面', proposal.screens.map(item => item.action ? `${item.name} — ${item.action}` : item.name)],
    ['API', proposal.endpoints.map(item => `${item.method} ${item.path}`)],
    ['クラス', proposal.classes.map(item => item.name)],
  ]) {
    if (!values.length) continue;
    const list = document.createElement('ul');
    list.append(...values.map(value => node('li', value)));
    byId('design-items').append(node('h3', title), list);
    byId('design').hidden = false;
  }
}

fetch('/api/plan').then(response => {
  if (!response.ok) throw Error();
  return response.json();
}).then(renderPlan).catch(() => {
  byId('status').textContent = '企画書を読み込めませんでした。';
});
