class ProjectApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(path, { token, json, ...options } = {}) {
  const headers = new Headers(options.headers);
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (json !== undefined) {
    headers.set('Content-Type', 'application/json');
    options.body = JSON.stringify(json);
  }
  const response = await fetch(path, { ...options, headers, cache: 'no-store' });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    const validation = Array.isArray(detail) && detail[0];
    const message = typeof detail === 'string' ? detail
      : validation ? `${validation.loc.slice(1).join(' / ')} — ${validation.msg}`
      : `HTTP ${response.status}`;
    throw new ProjectApiError(response.status, message);
  }
  return response;
}

async function json(path, options) {
  return (await request(path, options)).json();
}

export function workspaceSettings() {
  return json('/api/project-workspace/settings');
}

export function createProject(project) {
  return json('/api/knowledge/projects', { method: 'POST', json: project });
}

export function connectProject({ pid, token }) {
  const id = encodeURIComponent(pid);
  const base = `/api/knowledge/projects/${id}`;
  const review = `/api/compute/projects/${id}/review`;
  const compute = `/api/compute/projects/${id}`;
  const xmi = `/api/media_io/projects/${id}/xmi`;
  return {
    load: () => json(base, { token }),
    save: (version, document) => json(base, { token, method: 'PUT', json: { version, document } }),
    builds: () => json(`${base}/builds`, { token }),
    generate: version => json(`${base}/builds`, { token, method: 'POST', json: { version } }),
    downloadBuild: async (version, generation) => (await request(
      `${base}/builds/${version}/zip?generation=${generation}`, { token },
    )).blob(),
    analyzeSources: files => json(`${compute}/source-analysis`, { token, method: 'POST', json: { files } }),
    savedDesign: () => json(`${compute}/design`, { token }),
    designDraft: document => json(`${compute}/design`, { token, method: 'POST', json: document }),
    history: () => json(`${base}/history`, { token }),
    revision: version => json(`${base}/history/${version}`, { token }),
    reviewSaved: () => json(review, { token }),
    reviewDraft: document => json(review, { token, method: 'POST', json: document }),
    previewXmi: file => json(`${xmi}/preview`, {
      token, method: 'POST', body: file, headers: { 'Content-Type': 'application/xml' },
    }),
    exportXmi: async () => (await request(xmi, { token })).blob(),
  };
}
