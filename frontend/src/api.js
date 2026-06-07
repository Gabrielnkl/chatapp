import { EventSourcePolyfill } from 'event-source-polyfill';

const API_BASE = '/api';

function getHeaders(token, extra = {}) {
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
    ...extra,
  };
}

export async function apiRequest(path, { method = 'GET', body, token, headers = {} } = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers: getHeaders(token, headers),
    body: body != null ? JSON.stringify(body) : undefined,
  });

  if (!response.ok) {
    let error = response.statusText;
    try {
      const payload = await response.json();
      error = payload.detail || payload.error || error;
    } catch (e) {
      // ignore parse failure
    }
    throw new Error(error);
  }

  return response.json();
}

export function connectStream(runId, token, handlers) {
  const source = new EventSourcePolyfill(`${API_BASE}/stream/${runId}`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
    heartbeatTimeout: 45000,
  });

  source.addEventListener('agent_started', (event) => {
    handlers.onAgentStarted?.(JSON.parse(event.data));
  });
  source.addEventListener('agent_done', (event) => {
    handlers.onAgentDone?.(JSON.parse(event.data));
  });
  source.addEventListener('agent_failed', (event) => {
    handlers.onAgentFailed?.(JSON.parse(event.data));
  });
  source.addEventListener('assistant_chunk', (event) => {
    handlers.onAssistantChunk?.(JSON.parse(event.data));
  });
  source.addEventListener('final', (event) => {
    handlers.onFinal?.(JSON.parse(event.data));
    source.close();
  });
  source.addEventListener('error', (event) => {
    handlers.onError?.(event);
    source.close();
  });

  return source;
}
