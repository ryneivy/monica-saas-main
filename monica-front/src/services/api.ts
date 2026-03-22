const API_BASE = import.meta.env.VITE_API_BASE || ''

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (res.status === 401) {
    window.dispatchEvent(new CustomEvent('auth:expired'))
    throw new Error('未登录')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || `HTTP ${res.status}`)
  }
  return res.json()
}

export interface GameState {
  stage: string
  closeness: number
  trust: number
  game_time: string
  day: number
  progress: number
  won: boolean
}

export interface SettingsData {
  llm_model: string
  llm_api_key: string
  llm_api_base: string
  invites_remaining: number
  daily_used: number
  daily_limit: number
}

export interface HistoryMessage {
  role: string
  content: string
  timestamp: string
}

export const api = {
  login: (code: string) =>
    request<{ ok: boolean }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),

  logout: () =>
    request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),

  getGame: () =>
    request<GameState>('/api/game'),

  getHistory: (limit = 50) =>
    request<HistoryMessage[]>(`/api/history?limit=${limit}`),

  fastForward: (hours: number) =>
    request<{ game_time: string; day: number }>(`/api/fast-forward?hours=${hours}`, { method: 'POST' }),

  getSettings: () =>
    request<SettingsData>('/api/settings'),

  saveLLM: (data: { model: string; api_key: string; api_base: string }) =>
    request<{ ok: boolean }>('/api/settings/llm', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  generateInvite: () =>
    request<{ code: string }>('/api/settings/invite', { method: 'POST' }),

  resetMonica: () =>
    request<{ ok: boolean }>('/api/settings/reset', { method: 'POST' }),

  getNotifications: () =>
    request<Array<{ id: number; title: string; content: string; created_at: string }>>('/api/notifications'),
}
