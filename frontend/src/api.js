const apiBase = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')

function sessionToken() {
  let token = sessionStorage.getItem('analyst_session')
  if (!token) {
    token = `${crypto.randomUUID()}-${crypto.randomUUID()}`
    sessionStorage.setItem('analyst_session', token)
  }
  return token
}

export async function api(path, options = {}) {
  let response
  try {
    response = await fetch(`${apiBase}${path}`, {
      ...options,
      headers: { 'X-Session-Token': sessionToken(), ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
    })
  } catch {
    throw new Error('Cannot reach the analysis API. Check the backend URL and service status.')
  }
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = payload.detail
    throw new Error(typeof detail === 'string' ? detail : detail?.message || payload.error || `Request failed (${response.status})`)
  }
  return payload
}

export async function imageBlob(runId, frameId) {
  const response = await fetch(`${apiBase}/runs/${runId}/frames/${frameId}/image`, { headers: { 'X-Session-Token': sessionToken() } })
  if (!response.ok) return null
  return URL.createObjectURL(await response.blob())
}
