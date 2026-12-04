export async function api(path, { method = 'GET', body } = {}) {
  const form = body instanceof FormData  // file uploads: the browser sets the multipart header itself
  const res = await fetch(`/api${path}`, {
    method,
    headers: body && !form ? { 'Content-Type': 'application/json' } : undefined,
    body: body && !form ? JSON.stringify(body) : body,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail ?? res.statusText))
  return data
}

export const pct = (v, d = 0) => (v == null ? '—' : `${(v * 100).toFixed(d)}%`)
