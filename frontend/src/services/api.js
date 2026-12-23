const apiBase = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(message, status = 0, code = 'network_error') {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

async function request(path, options) {
  let response
  try {
    response = await fetch(`${apiBase}${path}`, options)
  } catch {
    throw new ApiError('Cannot reach the IMGYN backend. Check that the API server is running.')
  }
  const contentType = response.headers?.get?.('content-type') || ''
  if (contentType && !contentType.toLowerCase().includes('application/json')) {
    throw new ApiError(
      'The API request returned a web page instead of JSON. Set VITE_API_BASE_URL to your FastAPI backend origin and rebuild the frontend, or start the local backend on port 8000.',
      response.status,
      'api_origin_misconfigured',
    )
  }
  if (!response.ok) {
    let body
    try { body = await response.json() } catch { body = null }
    throw new ApiError(body?.error?.message || body?.detail || `Backend request failed (${response.status}).`, response.status, body?.error?.code)
  }
  return response
}

export async function getConfig() {
  return (await request('/api/v1/config')).json()
}

export async function listBatches() {
  const body = await (await request('/api/v1/batches')).json()
  return body.batches || []
}

export async function getBatch(batchId) {
  const [batchResponse, imagesResponse] = await Promise.all([
    request(`/api/v1/batches/${encodeURIComponent(batchId)}`),
    request(`/api/v1/batches/${encodeURIComponent(batchId)}/images`),
  ])
  const batch = await batchResponse.json()
  const imageBody = await imagesResponse.json()
  return { ...batch, images: imageBody.images || [] }
}

export async function createBatch(files, transformations, batchName = '') {
  const body = new FormData()
  files.forEach((file) => body.append('files', file, file.name))
  body.append('transformations', JSON.stringify(transformations))
  body.append('batch_name', batchName)
  return (await request('/api/v1/batches', { method: 'POST', body })).json()
}

export function imageResultUrl(batchId, imageId) {
  return `${apiBase}/api/v1/batches/${encodeURIComponent(batchId)}/images/${encodeURIComponent(imageId)}`
}

export function batchZipUrl(batchId) {
  return `${apiBase}/api/v1/batches/${encodeURIComponent(batchId)}/download`
}

export function batchWebSocketUrl(batchId) {
  const base = new URL(apiBase || '/', window.location.href)
  base.protocol = base.protocol === 'https:' ? 'wss:' : 'ws:'
  base.pathname = `${base.pathname.replace(/\/$/, '')}/api/v1/ws/batches/${encodeURIComponent(batchId)}`
  base.search = ''
  base.hash = ''
  return base.toString()
}
