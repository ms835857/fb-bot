// The same workspace can run in Chromium's app window on Linux.
async function localRequest(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Dispatch request failed.');
  return result;
}

async function invoke(command, {action, operation, payload} = {}) {
  if (command === 'read_telemetry') return localRequest('/api/telemetry');
  if (command === 'deck_control') return localRequest('/api/lifecycle', {action});
  if (command === 'render_packs') {
    return action === 'list' ? localRequest('/api/packs') : localRequest('/api/packs/' + action, payload ?? {});
  }
  if (command === 'workspace_api') {
    if (operation === 'readSettings') return localRequest('/api/state');
    if (operation === 'readJobs') return localRequest('/api/workspace/jobs');
    if (operation === 'saveSettings') return localRequest('/api/settings', payload);
  }
  if (command === 'instagram_workflow') {
    const base = '/api/instagram';
    if (action === 'read') return localRequest(base);
    if (['connect', 'wake', 'insights'].includes(action)) return localRequest(base + '/' + action, payload);
    if (Number.isSafeInteger(payload?.id) && payload.id > 0) {
      if (['page_plan', 'page_schedule', 'page_refresh', 'page_reconcile'].includes(action)) {
        return localRequest('/api/drafts/' + payload.id, {...payload, action: action === 'page_plan' ? 'plan' : action});
      }
      if (['plan', 'save', 'approve', 'reopen', 'publish', 'reconcile'].includes(action)) {
        return localRequest(base + '/post/' + payload.id, {...payload, action});
      }
    }
  }
  throw new Error('Unsupported Dispatch operation.');
}

window.__TAURI__ ??= {core: {invoke}};
