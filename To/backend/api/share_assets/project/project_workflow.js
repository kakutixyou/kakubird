const NS = 'http://www.w3.org/2000/svg';
const WIDTH = 840;
const LANE_WIDTH = WIDTH / 2;
const ROW_HEIGHT = 104;
const TOP = 105;

function svgElement(tag, attributes, text) {
  const element = document.createElementNS(NS, tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  if (text !== undefined) element.textContent = text;
  return element;
}

function shape(step) {
  const { x, y, kind } = step;
  const common = { stroke: '#52675b', 'stroke-width': 1.5, fill: '#fffefa' };
  if (kind === 'decision') {
    return svgElement('polygon', {
      ...common, fill: '#fff4dd', points: `${x},${y - 35} ${x + 137},${y} ${x},${y + 35} ${x - 137},${y}`,
    });
  }
  return svgElement('rect', {
    ...common, x: x - 135, y: y - 31, width: 270, height: 62, rx: kind === 'end' ? 31 : 9,
    ...(kind === 'retry' ? { 'stroke-dasharray': '6 4', fill: '#eef2fb' } : {}),
    ...(kind === 'end' ? { fill: '#dceee3' } : {}),
  });
}

function layout(steps) {
  const positions = new Map();
  let row = -1;
  let previous;
  let paired = false;
  for (const step of steps) {
    // Consecutive operations across a lane boundary can share a row, so a handoff is horizontal.
    const horizontal = !paired && previous?.next_id === step.id && previous.lane !== step.lane
      && previous.kind === 'task' && step.kind === 'task';
    if (!horizontal) row += 1;
    paired = horizontal;
    positions.set(step.id, {
      ...step, x: step.lane === 'customer' ? 210 : 630, y: TOP + row * ROW_HEIGHT,
    });
    previous = step;
  }
  return positions;
}

function lines(text, width = 15) {
  const characters = [...text];
  const result = [];
  while (characters.length && result.length < 2) result.push(characters.splice(0, width).join(''));
  if (characters.length) result[1] = result[1].slice(0, -1) + '…';
  return result;
}

function drawEdge(root, from, to, failure, marker, outerX, yOffset) {
  let path;
  let labelX;
  let labelY;
  const fromHeight = from.kind === 'decision' ? 35 : 31;
  const toHeight = to.kind === 'decision' ? 35 : 31;
  if (to.y < from.y) {
    const start = from.x + 137;
    // Enter an earlier step above its row, clearing the other lane's node on that row.
    const top = to.y - toHeight - 14;
    const entry = to.kind === 'decision' ? to.x : to.x + 54;
    path = `M ${start} ${from.y} H ${outerX} V ${top} H ${entry} V ${to.y - toHeight}`;
    labelX = Math.max(from.x + 145, WIDTH - 85);
    labelY = from.y - 9;
  } else if (from.y === to.y) {
    const sign = Math.sign(to.x - from.x);
    path = `M ${from.x + sign * 135} ${from.y} H ${to.x - sign * 135}`;
    labelX = (from.x + to.x) / 2;
    labelY = from.y - 9;
  } else {
    const start = from.y + fromHeight;
    const end = to.y - toHeight;
    const mid = (start + end) / 2 + yOffset;
    path = `M ${from.x} ${start} V ${mid} H ${to.x} V ${end}`;
    labelX = from.x === to.x ? from.x + 59 : (from.x + to.x) / 2;
    labelY = mid - 7;
  }
  const color = failure ? '#963d2b' : '#245840';
  root.append(svgElement('path', {
    d: path, fill: 'none', stroke: color, 'stroke-width': 2,
    ...(failure ? { 'stroke-dasharray': '6 4' } : {}),
    'marker-end': `url(#${marker})`,
  }));
  if (from.kind === 'decision') {
    root.append(svgElement('text', {
      x: labelX, y: labelY, 'text-anchor': 'middle', fill: color, 'font-size': 14,
    }, (from.label === '認証結果' ? '認証' : '') + (failure ? '失敗' : '成功')));
  }
}

export function workflowDiagram(steps, key, label = '業務フロー') {
  const positions = layout(steps);
  const farthest = Math.max(TOP, ...Array.from(positions.values(), step => step.y));
  const height = farthest + 64;
  const backward = steps.reduce((count, step) => count + [step.next_id, step.failure_id]
    .filter(id => positions.get(id)?.y < positions.get(step.id).y).length, 0);
  const width = WIDTH + (backward ? 28 + backward * 16 : 0);
  const root = svgElement('svg', {
    xmlns: NS, viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': label,
    'font-family': 'system-ui, sans-serif',
  });
  const good = `workflow-arrow-${key}`;
  const bad = `workflow-failure-${key}`;
  const defs = svgElement('defs', {});
  for (const [id, color] of [[good, '#245840'], [bad, '#963d2b']]) {
    const marker = svgElement('marker', {
      id, markerWidth: 8, markerHeight: 8, refX: 7, refY: 4, orient: 'auto',
    });
    marker.append(svgElement('path', { d: 'M0 0 L8 4 L0 8 Z', fill: color }));
    defs.append(marker);
  }
  root.append(defs);
  for (const [i, title] of ['顧客', 'システム'].entries()) {
    const x = i * LANE_WIDTH;
    root.append(
      svgElement('rect', { x, y: 0, width: LANE_WIDTH, height, fill: i ? '#edf1f5' : '#f2f6ed', stroke: '#bdc9bf' }),
      svgElement('rect', { x, y: 0, width: LANE_WIDTH, height: 47, fill: i ? '#dce7ee' : '#dce9dc', stroke: '#bdc9bf' }),
      svgElement('text', { x: x + LANE_WIDTH / 2, y: 30, 'text-anchor': 'middle', fill: '#223c30', 'font-weight': 700 }, title),
    );
  }
  let returnLane = 0;
  for (const step of positions.values()) {
    for (const [targetId, failure] of [[step.next_id, false], [step.failure_id, true]]) {
      const target = positions.get(targetId);
      if (!target) continue;
      const outerX = target.y < step.y ? WIDTH + 18 + returnLane++ * 16 : 0;
      drawEdge(root, step, target, failure, failure ? bad : good, outerX, failure ? 5 : -5);
    }
  }
  for (const step of positions.values()) {
    const node = svgElement('g', { 'data-step': step.id, 'data-kind': step.kind });
    node.append(svgElement('title', {}, step.label), shape(step));
    const text = lines(step.kind === 'retry' ? '↻ ' + step.label : step.label, step.kind === 'decision' ? 11 : 15);
    text.forEach((line, i) => {
      node.append(svgElement('text', {
        x: step.x, y: step.y + 5 + (i - (text.length - 1) / 2) * 18,
        'text-anchor': 'middle', 'font-size': 16, 'font-weight': 650, fill: '#263e31',
      }, line));
    });
    root.append(node);
  }
  return root;
}
