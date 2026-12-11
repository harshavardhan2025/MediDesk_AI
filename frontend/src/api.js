const API_BASE = import.meta.env.VITE_API_URL || '';

export function getToken() {
  return localStorage.getItem('medidesk_token');
}

export function setToken(token) {
  if (token) localStorage.setItem('medidesk_token', token);
  else localStorage.removeItem('medidesk_token');
}

export async function apiFetch(path, options = {}) {
  const token = getToken();
  const headers = { ...(options.headers || {}) };
  if (!(options.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401) {
    setToken(null);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

export function connectDashboardWS(onMessage, onStatusChange) {
  const apiBase = import.meta.env.VITE_API_URL || '';
  let proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  let host = import.meta.env.VITE_WS_HOST || window.location.host;
  if (!import.meta.env.VITE_WS_HOST && apiBase) {
    try {
      const parsed = new URL(apiBase);
      proto = parsed.protocol === 'https:' ? 'wss:' : 'ws:';
      host = parsed.host;
    } catch {
      // keep default
    }
  }
  let ws = null;
  let stopped = false;
  let timer = null;

  const connect = () => {
    if (stopped) return;
    ws = new WebSocket(`${proto}//${host}/ws/dashboard`);
    ws.onopen = () => onStatusChange?.(true);
    ws.onmessage = (evt) => {
      try {
        onMessage(JSON.parse(evt.data));
      } catch {
        // ignore malformed
      }
    };
    ws.onclose = () => {
      onStatusChange?.(false);
      if (!stopped) {
        timer = setTimeout(connect, 2500);
      }
    };
    ws.onerror = () => ws?.close();
  };

  connect();

  return () => {
    stopped = true;
    if (timer) clearTimeout(timer);
    ws?.close();
  };
}
