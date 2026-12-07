import { zoneToApi } from './mapping';

const BACKEND_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');

export const VIDEO_FEED_URL = `${BACKEND_URL}/api/video_feed`;
export const EVENTS_URL = `${BACKEND_URL.replace(/^http/, 'ws')}/ws/events`;

// snapshot_url comes from the backend as a path, e.g. /api/incidents/3/snapshot
export const backendUrl = (path) => `${BACKEND_URL}${path}`;

async function request(path, { method = 'GET', body } = {}) {
  let response;
  try {
    response = await fetch(backendUrl(`/api${path}`), {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error('Serverul Vigilo nu răspunde.');
  }
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    const reason = Array.isArray(detail) ? detail.map((item) => item.msg).join('; ') : detail;
    throw new Error(`Cererea a eșuat (${response.status})${reason ? `: ${reason}` : ''}`);
  }
  return response.status === 204 ? null : response.json();
}

export const apiService = {
  listeazaZone: () => request('/zones'),
  salveazaZona: (zona) => request('/zones', { method: 'POST', body: zoneToApi(zona) }),
  stergeZona: (idZona) => request(`/zones/${idZona}`, { method: 'DELETE' }),

  listeazaReguli: () => request('/rules'),
  salveazaRegula: (regula) => request('/rules', { method: 'POST', body: regula }),
  stergeRegula: (idRegula) => request(`/rules/${idRegula}`, { method: 'DELETE' }),

  getArming: () => request('/arming'),
  saveArming: (arming) => request('/arming', { method: 'PUT', body: arming }),

  getSource: () => request('/source'),
  saveSource: (source) => request('/source', { method: 'PUT', body: source }),

  listIncidents: (limit) => request(`/incidents?limit=${limit}`),
  // action: 'ack' | 'false_alarm' | 'snooze'
  resolveIncident: (id, action) => request(`/incidents/${id}/${action}`, { method: 'POST' }),
};
