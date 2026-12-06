// Miku's endpoints. Separate file so api/client.js stays untouched.
import { getToken } from './client.js'

const API_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

async function call(path, { method = 'GET', body } = {}) {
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

export const miku = {
  react: (body) => call('/api/miku/react', { method: 'POST', body }), // check-in numbers (+ speak flag)
  ask: (question, speak) => call('/api/miku/ask', { method: 'POST', body: { question, speak } }),
  knowledge: () => call('/api/miku/knowledge'), // what Miku knows about the trained models
  status: () => call('/api/miku/status'), // which AIs and voice are online
  outlook: (location) => {
    const query = location
      ? '?' + new URLSearchParams(location).toString()
      : ''
    return call('/api/miku/outlook' + query)
  }, // look-ahead risk from habits + weather forecast
  outlookComment: (speak, location) =>
    call('/api/miku/outlook/comment', { method: 'POST', body: { speak, ...location } }),
  weatherAnalysis: () => call('/api/miku/analytics/weather'), // star schema: sleep by temperature band
}
