const fields = {
  title: '企画名',
  overview: '背景・概要',
  audience: '対象ユーザー',
  goals: '目的・成功指標',
  scope: 'スコープ',
  acceptance: '受け入れ条件',
  usecases: 'ユースケースメモ',
};

export function bindProposal(root, onEdit) {
  let document;
  const inputs = [...root.querySelectorAll('[data-proposal]')];
  for (const input of inputs) {
    input.addEventListener('input', () => {
      const key = input.dataset.proposal;
      const target = key === 'overview' || key === 'usecases' ? document : document.proposal;
      target[key] = input.value;
      onEdit();
    });
  }
  return {
    show(value) {
      document = value;
      for (const input of inputs) {
        const key = input.dataset.proposal;
        input.value = document.proposal[key] ?? document[key] ?? '';
      }
    },
    setReadOnly(readOnly) {
      inputs.forEach(input => { input.readOnly = readOnly; });
    },
  };
}

function inline(value) {
  return value.replace(/\s+/g, ' ').trim();
}

export function proposalMarkdown(document) {
  const { title, ...sections } = document.proposal;
  const blocks = [`# ${inline(title) || '企画書'}`];
  for (const [key, value] of Object.entries({
    overview: document.overview,
    ...sections,
    usecases: document.usecases,
  })) {
    if (value.trim()) blocks.push(`## ${fields[key]}\n\n${value.trim()}`);
  }
  if (document.usecase_items.length) {
    blocks.push('## 構造化ユースケース');
    for (const usecase of document.usecase_items) {
      blocks.push(`### ${inline(usecase.name)}\n\n- アクター: ${inline(usecase.actor)}`);
      for (const [key, label] of Object.entries({
        precondition: '事前条件', flow: '基本フロー', exception: '例外フロー',
      })) {
        if (usecase[key].trim()) blocks.push(`**${label}**\n\n${usecase[key].trim()}`);
      }
    }
  }
  if (document.screens.length) {
    blocks.push('## 画面', document.screens.map(screen =>
      `- ${inline(screen.name)}${screen.action.trim() ? ' — ' + inline(screen.action) : ''}`).join('\n'));
  }
  if (document.endpoints.length) {
    blocks.push('## API候補', document.endpoints.map(endpoint =>
      `- \`${endpoint.method} ${endpoint.path}\``).join('\n'));
  }
  if (document.classes.length) {
    blocks.push('## 概念クラス', document.classes.map(node =>
      `- ${inline(node.name)}${node.attributes.length ? ' — ' + node.attributes.map(inline).join('、') : ''}`).join('\n'));
  }
  return blocks.join('\n\n') + '\n';
}
