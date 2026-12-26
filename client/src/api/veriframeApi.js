export async function fetchHealth() {
  const res = await fetch('/api/health');
  if (!res.ok) throw new Error(`Health check failed (${res.status})`);
  return res.json();
}

export async function fetchCapabilities(refresh = false) {
  const qs = refresh ? '?refresh=1' : '';
  const res = await fetch(`/api/system/capabilities${qs}`);
  if (!res.ok) throw new Error(`Capabilities check failed (${res.status})`);
  return res.json();
}

export async function fetchRuns({ q = '', status = 'all', sync = false } = {}) {
  const params = new URLSearchParams();
  if (q) params.set('q', q);
  if (status && status !== 'all') params.set('status', status);
  if (sync) params.set('sync', '1');
  const res = await fetch(`/api/runs?${params.toString()}`);
  if (!res.ok) throw new Error(`Failed to load runs (${res.status})`);
  return res.json();
}

export async function syncRuns() {
  const res = await fetch('/api/runs/sync', { method: 'POST' });
  if (!res.ok) throw new Error(`Sync failed (${res.status})`);
  return res.json();
}

export async function fetchRunDetail(runId) {
  const res = await fetch(`/api/runs/${encodeURIComponent(runId)}`);
  if (!res.ok) throw new Error(`Failed to load run ${runId} (${res.status})`);
  return res.json();
}

export async function startRun(payload) {
  const res = await fetch('/api/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Launch failed (${res.status})`);
  return data;
}

export async function cancelRun(runId) {
  const res = await fetch(`/api/runs/${encodeURIComponent(runId)}/cancel`, {
    method: 'POST',
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Cancel failed (${res.status})`);
  return data;
}

export function subscribeRunStream(runId, handlers = {}) {
  const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/stream`);

  es.addEventListener('snapshot', (ev) => {
    try {
      handlers.onSnapshot?.(JSON.parse(ev.data));
    } catch {
      // ignore parse error
    }
  });

  es.addEventListener('log', (ev) => {
    try {
      handlers.onLog?.(JSON.parse(ev.data));
    } catch {
      // ignore
    }
  });

  es.addEventListener('stage', (ev) => {
    try {
      handlers.onStage?.(JSON.parse(ev.data));
    } catch {
      // ignore
    }
  });

  es.addEventListener('artifact', (ev) => {
    try {
      handlers.onArtifact?.(JSON.parse(ev.data));
    } catch {
      // ignore
    }
  });

  es.addEventListener('done', (ev) => {
    try {
      handlers.onDone?.(JSON.parse(ev.data));
    } finally {
      es.close();
    }
  });

  es.onerror = (err) => {
    handlers.onError?.(err);
  };

  return () => es.close();
}
