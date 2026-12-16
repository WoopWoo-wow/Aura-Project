// Miku's endpoints. Separate file so api/client.js stays untouched.
import { API_URL, assertApiUrl, getToken } from './client.js'

async function call(path, { method = 'GET', body } = {}) {
  assertApiUrl()
  let res
  try {
    res = await fetch(API_URL + path, {
      method,
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + getToken() },
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('Cannot reach Miku. Is the backend running with main_ai?')
  }
  let data = null
  try {
    data = await res.json()
  } catch {
    // non-JSON body
  }
  if (!res.ok) {
    const msg = data && typeof data.detail === 'string' ? data.detail : 'Miku request failed (' + res.status + ')'
    const error = new Error(
      res.status === 404 ? 'Miku is not installed on this backend. Start it with: uvicorn main_ai:app' : msg,
    )
    error.status = res.status
    throw error
  }
  return data
}

function locationParams(location) {
  const params = new URLSearchParams()
  for (const key of ['latitude', 'longitude', 'timezone']) {
    if (location?.[key] != null) params.set(key, location[key])
  }
  return params
}

export const miku = {
  react: (body) => call('/api/miku/react', { method: 'POST', body }), // check-in numbers (+ speak flag)
  ask: (question, speak, timezone) =>
    call('/api/miku/ask', { method: 'POST', body: { question, speak, timezone } }),
  knowledge: () => call('/api/miku/knowledge'), // what Miku knows about the trained models
  status: () => call('/api/miku/status'), // which AIs and voice are online
  searchLocations: (query) => {
    const params = new URLSearchParams({ q: query })
    return call('/api/miku/weather/locations?' + params)
  },
  currentWeather: ({ latitude, longitude, timezone }) => {
    const params = new URLSearchParams({ latitude, longitude, timezone: timezone || 'auto' })
    return call('/api/miku/weather/current?' + params)
  },
  outlook: (location) => {
    const params = locationParams(location)
    const query = params.size
      ? '?' + params.toString()
      : ''
    return call('/api/miku/outlook' + query)
  }, // look-ahead risk from habits + weather forecast
  outlookComment: (speak, location) =>
    call('/api/miku/outlook/comment', {
      method: 'POST',
      body: { speak, ...Object.fromEntries(locationParams(location)) },
    }),
  weatherAnalysis: () => call('/api/miku/analytics/weather'), // star schema: sleep by temperature band
}
