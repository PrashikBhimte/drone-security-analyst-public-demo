const apiBase = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
const RETRY_DELAYS_MS = [2000, 4000, 6000]
const ATTEMPT_TIMEOUT_MS = 15000

function sessionToken() {
  let token = sessionStorage.getItem('analyst_session')
  if (!token) {
    token = `${crypto.randomUUID()}-${crypto.randomUUID()}`
    sessionStorage.setItem('analyst_session', token)
  }
  return token
}

export async function api(path, options = {}) {
  const { onRetry, timeoutMs = ATTEMPT_TIMEOUT_MS, ...requestOptions } = options
  const canRetry = (requestOptions.method || 'GET').toUpperCase() === 'GET'
  const attempts = canRetry ? RETRY_DELAYS_MS.length + 1 : 1
  for (let attempt = 0; attempt < attempts; attempt++) {
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), timeoutMs)
    let retryable = false
    try {
      const response = await fetch(`${apiBase}${path}`, {
        ...requestOptions,
        signal: controller.signal,
        headers: { 'X-Session-Token': sessionToken(), ...(requestOptions.body ? { 'Content-Type': 'application/json' } : {}), ...requestOptions.headers },
      })
      const payload = await response.json().catch(() => ({}))
      if (response.ok) return payload
      retryable = [502, 503, 504].includes(response.status)
      if (!retryable || !canRetry) {
        const detail = payload.detail
        throw new Error(typeof detail === 'string' ? detail : detail?.message || payload.error || `Request failed (${response.status})`)
      }
    } catch (error) {
      if (!retryable && !(error instanceof TypeError) && error?.name !== 'AbortError') throw error
      retryable = true
    } finally {
      clearTimeout(timeout)
    }
    if (attempt === attempts - 1) break
    onRetry?.(attempt + 2, attempts)
    await new Promise(resolve => setTimeout(resolve, RETRY_DELAYS_MS[attempt]))
  }
  throw new Error(canRetry
    ? 'The backend is still waking or unavailable. Wait a minute, then select Retry connection.'
    : 'The backend could not be reached. Check service status before submitting again.')
}

export async function imageBlob(runId, frameId) {
  const response = await fetch(`${apiBase}/runs/${runId}/frames/${frameId}/image`, { headers: { 'X-Session-Token': sessionToken() } })
  if (!response.ok) return null
  return URL.createObjectURL(await response.blob())
}
