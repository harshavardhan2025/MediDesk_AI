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

export function connectDashboardWS(onMessage) {
  const host = import.meta.env.VITE_WS_HOST || window.location.host;
  const isSecure = API_BASE.startsWith('https://') || window.location.protocol === 'https:';
  const proto = isSecure ? 'wss:' : 'ws:';
  try {
    const ws = new WebSocket(`${proto}//${host}/ws/dashboard`);
    ws.onmessage = (evt) => {
      try {
        onMessage(JSON.parse(evt.data));
      } catch {
        // ignore malformed
      }
    };
    return ws;
  } catch {
    return null;
  }
}
