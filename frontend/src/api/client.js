// All talking to the backend happens in this one file.
// Change VITE_API_URL in .env to point at a deployed backend.
export const API_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'
const TOKEN_KEY = 'aura_token'

export function assertApiUrl() {
  if (
    typeof window !== 'undefined'
    && window.location.protocol === 'https:'
    && /^https?:\/\/(localhost|127\.0\.0\.1)(:\\d+)?(?:\/|$)/.test(API_URL)
  ) {
    throw new Error(
      'Deployment configuration error: this GitHub Pages build is using localhost as the API. Set AURA_API_URL to the Render HTTPS backend URL and redeploy.',
    )
  }
}

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (token) => localStorage.setItem(TOKEN_KEY, token)
export const clearToken = () => localStorage.removeItem(TOKEN_KEY)

// AuthContext registers a function here so an expired token logs the user out.
let onUnauthorized = () => {}
export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn
}

function errorMessage(data, status) {
  if (data && typeof data.detail === 'string') return data.detail
  if (data && Array.isArray(data.detail)) {
    // validation errors (422) come as a list
    return data.detail.map((d) => (d.loc || []).slice(1).join('.') + ': ' + d.msg).join('; ')
  }
  return 'Request failed (' + status + ')'
}

async function request(path, { method = 'GET', body, auth = true, responseType = 'json' } = {}) {
  assertApiUrl()
  const headers = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (auth && token) headers.Authorization = 'Bearer ' + token

  let res
  try {
    res = await fetch(API_URL + path, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('Cannot reach the server. Is the backend running?')
  }

  if (responseType === 'blob' && res.ok) return res.blob()

  let data = null
  try {
    data = await res.json()
  } catch {
    // empty or non-JSON body
  }

  if (auth && (res.status === 401 || res.status === 403)) onUnauthorized()
  if (!res.ok) throw new Error(errorMessage(data, res.status))
  return data
}

export const api = {
  // accounts
  register: (body) => request('/api/auth/register', { method: 'POST', body, auth: false }),
  login: (body) => request('/api/auth/login', { method: 'POST', body, auth: false }),
  resendVerification: (email) =>
    request('/api/auth/resend-verification', { method: 'POST', body: { email }, auth: false }),
  verifyEmail: (body) => request('/api/auth/verify', { method: 'POST', body, auth: false }),
  me: () => request('/api/me'),
  activity: () => request('/api/me/activity'),
  updateSettings: (body) => request('/api/me', { method: 'PATCH', body }),
  updateProfile: (body) => request('/api/me/profile', { method: 'PATCH', body }),
  updateProfilePicture: (body) => request('/api/me/profile-picture', { method: 'PUT', body }),
  deleteProfilePicture: () => request('/api/me/profile-picture', { method: 'DELETE' }),
  resetHistory: (body) => request('/api/history/reset', { method: 'POST', body }),
  deleteAccount: (body) => request('/api/me', { method: 'DELETE', body }),
  // daily use
  dashboard: () => request('/api/dashboard'),
  checkin: (body) => request('/api/checkin', { method: 'POST', body }),
  editCheckin: (logDate, body) => request(`/api/checkin/${logDate}`, { method: 'PATCH', body }),
  deleteCheckin: (logDate) => request(`/api/checkin/${logDate}`, { method: 'DELETE' }),
  calendar: (year, month) => request(`/api/calendar?year=${year}&month=${month}`),
  exportHistory: () => request('/api/history/export', { responseType: 'blob' }),
  historyTrends: (fromDate, toDate) => {
    const query = new URLSearchParams({ from_date: fromDate, to_date: toDate })
    return request(`/api/history/trends?${query}`)
  },
  companionActions: () => request('/api/companion/actions'),
  createCompanionAction: (body) => request('/api/companion/actions', { method: 'POST', body }),
  updateCompanionAction: (actionId, body) =>
    request(`/api/companion/actions/${actionId}`, { method: 'PATCH', body }),
  focusSessions: (fromDate, toDate) => {
    const query = new URLSearchParams({ ...(fromDate && { from_date: fromDate }), ...(toDate && { to_date: toDate }) })
    return request(`/api/focus-sessions${query.size ? `?${query}` : ''}`)
  },
  createFocusSession: (body) => request('/api/focus-sessions', { method: 'POST', body }),
  bedtime: (wakeTime = '07:00', location) => {
    const query = new URLSearchParams({ wake_time: wakeTime, ...(location || {}) })
    return request(`/api/bedtime?${query}`)
  },
  // smart features (UI for these comes later)
  predict: (body) => request('/api/predict', { method: 'POST', body }),
  whatif: (body) => request('/api/whatif', { method: 'POST', body }),
  recovery: () => request('/api/recovery'),
  insights: () => request('/api/insights'),
}
