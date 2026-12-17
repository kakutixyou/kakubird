const kinds = { screen: '画面', class: 'クラス', api: 'API' };
const methods = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'];

export function fillOptions(select, items) {
  const previous = select.value;
  select.replaceChildren(...items.map(([value, text]) => new Option(text, value)));
  if (items.some(([value]) => value === previous)) select.value = previous;
}

export function makeId(prefix) {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return prefix + Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

function inputLabel(name, input) {
  const label = document.createElement('label');
  label.append(name, input);
  input.dataset.write = '';
  return label;
}

export function actionButton(text, action) {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.write = '';
  button.textContent = text;
  button.onclick = action;
  return button;
}

export function bindTraceability(root, onEdit) {
  const find = id => root.querySelector('#' + id);
  let model;
  let readOnly = true;
  const classSelections = [];

  function targets() {
    return [['screen', model.screens], ['class', model.classes], ['api', model.endpoints]]
      .flatMap(([type, items]) => items.map(item => ({
        type, id: item.id, name: item.name || `${item.method} ${item.path}`,
      })));
  }

  function setReadOnly(value) {
    readOnly = value;
    for (const control of root.querySelectorAll('[data-write]')) control.disabled = value;
  }

  function refresh() {
    const items = targets();
    for (const [item, select] of classSelections) fillClassSelection(item, select);
    fillOptions(find('traceuc'), model.usecase_items.map(item => [item.id, item.name]));
    fillOptions(find('tracetarget'), items.map(({ type, id, name }) => [
      `${type}:${id}`, `${kinds[type]} / ${name}`,
    ]));
    const rows = model.traces.map(trace => {
      const usecase = model.usecase_items.find(item => item.id === trace.usecase_id);
      const target = items.find(item => item.id === trace.target_id && item.type === trace.target_type);
      const row = document.createElement('div');
      row.className = 'row';
      row.append(
        `${usecase?.name ?? '削除済みUC ' + trace.usecase_id} → ${target?.name ?? '削除済み対象 ' + trace.target_id}`,
        actionButton('関連削除', () => {
          model.traces = model.traces.filter(item => item !== trace);
          onEdit();
          refresh();
        }),
      );
      return row;
    });
    find('tracelist').replaceChildren(...rows);
    setReadOnly(readOnly);
  }

  function fillClassSelection(item, select) {
    const classes = model.classes.map(node => [node.id, node.name]);
    if (item.entity_id && !classes.some(([id]) => id === item.entity_id)) {
      classes.push([item.entity_id, '削除済みのクラス']);
    }
    fillOptions(select, [['', 'ユースケースの対応から選ぶ'], ...classes]);
    select.value = item.entity_id || '';
  }

  function businessOptions(item) {
    const details = document.createElement('details');
    details.className = 'endpoint-options';
    const summary = document.createElement('summary');
    summary.textContent = '業務クラス・状態遷移';
    details.append(summary);
    const fields = document.createElement('div');
    fields.className = 'row';
    const entity = document.createElement('select');
    fillClassSelection(item, entity);
    classSelections.push([item, entity]);
    entity.onchange = () => {
      item.entity_id = entity.value || null;
      onEdit();
    };
    fields.append(inputLabel('業務クラス', entity));
    const meaning = [['field', '状態属性'], ['from_value', '遷移元'], ['to_value', '遷移先']];
    const inputs = meaning.map(([key, label]) => {
      const input = document.createElement('input');
      input.maxLength = 100;
      input.value = item.transition?.[key] || '';
      fields.append(inputLabel(label, input));
      return [key, input];
    });
    for (const [, input] of inputs) {
      input.oninput = () => {
        const rule = Object.fromEntries(inputs.map(([key, value]) => [key, value.value.trim()]));
        item.transition = Object.values(rule).some(Boolean) ? rule : null;
        onEdit();
      };
    }
    details.append(fields);
    return details;
  }

  function render() {
    const rows = [];
    classSelections.length = 0;
    for (const [key, fields] of [
      ['screens', [['name', '画面名', 100], ['action', '操作', 200]]],
      ['endpoints', [['method', 'HTTPメソッド'], ['path', 'APIパス', 200]]],
    ]) {
      for (const item of model[key]) {
        const row = document.createElement('div');
        row.className = 'row';
        for (const [field, label, maxLength] of fields) {
          const input = document.createElement(field === 'method' ? 'select' : 'input');
          if (field === 'method') fillOptions(input, methods.map(method => [method, method]));
          else input.maxLength = maxLength;
          input.value = item[field];
          input.oninput = () => {
            item[field] = input.value;
            onEdit();
            refresh();
          };
          row.append(inputLabel(label, input));
        }
        row.append(actionButton('削除', () => {
          model[key] = model[key].filter(element => element !== item);
          onEdit();
          render();
        }));
        if (key === 'endpoints') row.append(businessOptions(item));
        rows.push(row);
      }
    }
    find('designitems').replaceChildren(...rows);
    refresh();
  }

  function add(key, item) {
    if (model[key].length >= 100) return;
    model[key].push(item);
    onEdit();
    render();
  }

  find('screenadd').onclick = () => add('screens', { id: makeId('scr_'), name: '新しい画面', action: '' });
  find('apiadd').onclick = () => {
    const id = makeId('api_');
    add('endpoints', { id, method: 'GET', path: '/example-' + id.slice(-8) });
  };
  find('traceadd').onclick = () => {
    const usecase_id = find('traceuc').value;
    const [target_type, target_id] = find('tracetarget').value.split(':');
    if (!usecase_id || !target_id || model.traces.length >= 400) return;
    if (model.traces.some(trace => trace.usecase_id === usecase_id
      && trace.target_type === target_type && trace.target_id === target_id)) return;
    model.traces.push({ usecase_id, target_type, target_id });
    onEdit();
    refresh();
  };

  return {
    show(document) {
      model = document;
      render();
    },
    refresh,
    setReadOnly,
  };
}
