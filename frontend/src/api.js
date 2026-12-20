const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

export function getApiBase() {
  return API_BASE;
}

export function resolveAssetUrl(url) {
  if (!url) return '';
  if (/^(https?:|data:|blob:)/i.test(url)) return url;
  if (url.startsWith('/')) return `${API_BASE}${url}`;
  return `${API_BASE}/${url}`;
}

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
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  } catch {
    throw new Error('Cannot reach the MediDesk server. Please check your connection or wait for the backend to wake up.');
  }
  if (res.status === 401) {
    setToken(null);
  }
  const text = await res.text();
  let data = {};
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

function deriveWsHost() {
  if (import.meta.env.VITE_WS_HOST) return import.meta.env.VITE_WS_HOST.replace(/^wss?:\/\//i, '').replace(/\/+$/, '');
  if (API_BASE && /^https?:\/\//i.test(API_BASE)) {
    try {
      return new URL(API_BASE).host;
    } catch {
      // fall through
    }
  }
  return window.location.host;
}

export function connectDashboardWS(onMessage) {
  const host = deriveWsHost();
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
