const operationsLabel = {
  create: '登録', replace: '編集', update: '編集', delete: '削除',
};

function element(tag, text) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  return item;
}

function createButton(text, action) {
  const button = element('button', text);
  button.type = 'button';
  button.addEventListener('click', action);
  return button;
}

function url(spec, id) {
  return spec.parameter ? spec.path.replace(`{${spec.parameter}}`, encodeURIComponent(id)) : spec.path;
}

async function request(path, method = 'GET', data) {
  const response = await fetch(path, {
    method, headers: data === undefined ? {} : { 'Content-Type': 'application/json' },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw Error(typeof result.detail === 'string' ? result.detail : `操作に失敗しました（${response.status}）`);
  }
  return response.status === 204 ? null : response.json();
}

function makeField(field, record) {
  const isChoice = field.type === 'enum' || field.type === 'bool';
  const control = element(isChoice ? 'select' : 'input');
  if (isChoice) {
    control.append(new Option('選択してください', ''));
    if (field.type === 'bool') control.append(new Option('はい', 'true'), new Option('いいえ', 'false'));
    else control.append(...field.choices.map(choice => new Option(choice, choice)));
  } else if (field.type === 'int' || field.type === 'number') {
    control.type = 'number';
    control.step = field.type === 'int' ? '1' : 'any';
    if (field.min !== undefined) control.min = field.min;
  } else if (field.type === 'date') control.type = 'date';
  else control.maxLength = 4000;

  const initial = record ? record[field.name] : field.default;
  control.value = initial ?? '';
  control.required = field.required;
  const label = element('label');
  label.append(element('span', field.name), control);
  return { field, label, control };
}

function readField({ field, control }) {
  const value = control.value;
  if (value === '') return null;
  if (field.type === 'bool') return value === 'true';
  if (field.type === 'int' || field.type === 'number') return Number(value);
  return value;
}

function showMessage(status, text, error = false) {
  status.textContent = text;
  status.dataset.error = String(error);
}

function renderResource(resource, root) {
  const section = element('section');
  const title = resource.screen_names[0] || resource.label;
  const status = element('p');
  status.setAttribute('role', 'status');
  const formArea = element('div');
  const list = element('div');
  list.className = 'record-list';
  const spec = type => resource.operations.find(operation => operation.operation === type);
  const create = spec('create');
  const edit = spec('update') || spec('replace');
  const remove = spec('delete');
  const read = spec('get');
  // 画面は企画書のAPI候補に対応する操作だけを呼び出す。
  // 一覧候補が省略されても、登録済みのレコードは画面内の一覧で参照できる。
  const listOperation = spec('list');
  const transitions = resource.operations.filter(item => item.operation === 'transition');
  const cases = [...new Set(resource.operations.flatMap(item => item.use_cases))];

  function openForm(operation, record) {
    formArea.replaceChildren();
    const form = element('form');
    const heading = element('h3', record ? 'レコードを編集' : 'レコードを登録');
    const fields = resource.fields.filter(field => !field.managed).map(field => makeField(field, record));
    const save = element('button', record ? '変更を保存' : '登録する');
    save.type = 'submit';
    const cancel = createButton('キャンセル', () => formArea.replaceChildren());
    const actions = element('div');
    actions.className = 'record-actions';
    actions.append(save, cancel);
    form.append(heading, ...fields.map(field => field.label), actions);
    formArea.append(form);
    (fields[0]?.control || save).focus();
    form.addEventListener('submit', async event => {
      event.preventDefault();
      save.disabled = true;
      try {
        await request(url(operation, record?.id), operation.method, Object.fromEntries(
          fields.map(entry => [entry.field.name, readField(entry)]),
        ));
        formArea.replaceChildren();
        await refresh();
        showMessage(status, record ? '変更を保存しました。' : '登録しました。');
      } catch (error) {
        showMessage(status, error.message, true);
      } finally {
        save.disabled = false;
      }
    });
  }

  async function perform(operation, record, button) {
    if (operation.operation === 'delete' && !confirm('このレコードを削除しますか？')) return;
    button.disabled = true;
    try {
      await request(url(operation, record.id), operation.method);
      await refresh();
      showMessage(status, operation.operation === 'delete' ? '削除しました。' : '状態を更新しました。');
    } catch (error) {
      showMessage(status, error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  function renderRecord(record) {
    const article = element('article');
    const content = element('dl');
    const actions = element('div');
    actions.className = 'record-actions';
    const showFields = data => {
      content.replaceChildren(...resource.fields.flatMap(field => {
        const value = data[field.name];
        return [element('dt', field.name), element('dd', value === null || value === undefined ? '—' : String(value))];
      }));
    };
    showFields(record);
    if (read) actions.append(createButton('最新の詳細を表示', async () => {
      try {
        showFields(await request(url(read, record.id)));
        showMessage(status, '最新の内容を読み込みました。');
      } catch (error) {
        showMessage(status, error.message, true);
      }
    }));
    if (edit) actions.append(createButton('編集', () => openForm(edit, record)));
    for (const transition of transitions) {
      const rule = transition.transition;
      if (record[rule.field] === rule.from_value) {
        const action = createButton(`${rule.to_value}に変更`, () => perform(transition, record, action));
        actions.append(action);
      }
    }
    if (remove) {
      const button = createButton(operationsLabel.delete, () => perform(remove, record, button));
      actions.append(button);
    }
    article.append(content, actions);
    return article;
  }

  async function refresh() {
    const path = listOperation?.path ?? `/__workspace/records/${encodeURIComponent(resource.id)}`;
    const records = await request(path);
    list.replaceChildren(...(records.length ? records.map(renderRecord) : [element('p', 'まだレコードがありません。')]));
  }

  section.append(element('h2', title));
  if (cases.length) section.append(element('p', cases.join('、')));
  if (create) section.append(createButton('新規登録', () => openForm(create)));
  section.append(status, formArea, list);
  const endpoints = element('details');
  endpoints.append(element('summary', '使用するAPI'));
  const items = element('ul');
  items.append(...resource.operations.map(operation => element('li', `${operation.method} ${operation.path}`)));
  endpoints.append(items);
  section.append(endpoints);
  root.append(section);
  refresh().catch(error => showMessage(status, error.message, true));
}

export function renderBusiness(implementation) {
  const root = document.getElementById('business');
  root.replaceChildren();
  for (const resource of implementation.resources) renderResource(resource, root);
  if (implementation.issues.length) {
    const section = element('section');
    section.append(element('h2', '追加設定が必要なAPI候補'));
    const list = element('ul');
    list.append(...implementation.issues.map(issue =>
      element('li', `${issue.method} ${issue.path} · ${issue.reason}`)));
    section.append(list);
    root.append(section);
  }
}
