export const BATCH_EVENT_TYPES = new Set([
  'batch_started', 'batch_progress', 'image_started', 'image_completed', 'image_failed',
  'worker_update', 'queue_update', 'memory_update', 'batch_completed', 'batch_failed',
])

export function parseBatchEvent(raw, batchId) {
  try {
    const event = typeof raw === 'string' ? JSON.parse(raw) : raw
    if (!event || typeof event !== 'object' || !BATCH_EVENT_TYPES.has(event.type)) return null
    if (event.batch_id !== batchId || typeof event.timestamp !== 'string' || Number.isNaN(Date.parse(event.timestamp))) return null
    if (!event.data || typeof event.data !== 'object' || Array.isArray(event.data)) return null
    return event
  } catch {
    return null
  }
}

export function reduceBatchEvent(current, event) {
  const data = event.data
  if (event.type === 'batch_progress') {
    return { ...current, ...data, images: Array.isArray(data.images) ? data.images : current.images }
  }
  if (event.type === 'batch_started') return { ...current, status: 'processing' }
  if (event.type === 'batch_completed' || event.type === 'batch_failed') {
    return { ...current, ...data, status: data.status || (event.type === 'batch_failed' ? 'failed' : 'completed') }
  }
  if (event.type.startsWith('image_')) {
    return { ...current, images: current.images.map((image) => image.image_id === data.image_id ? { ...image, ...data } : image) }
  }
  return { ...current, ...data }
}

export function reconnectDelay(attempt) {
  return Math.min(1000 * (2 ** Math.max(0, attempt - 1)), 10000)
}

export function createBatchConnection({
  batchId,
  url,
  WebSocketImpl = globalThis.WebSocket,
  timers = globalThis,
  onState = () => {},
  onEvent = () => {},
  poll = async () => {},
  maxReconnects = 5,
  pollIntervalMs = 2000,
}) {
  let socket
  let reconnectTimer
  let pollTimer
  let attempts = 0
  let started = false
  let stopped = false
  let polling = false
  let state = 'idle'

  const setState = (next) => { state = next; onState(next) }
  const clearPolling = () => {
    polling = false
    if (pollTimer !== undefined) timers.clearTimeout(pollTimer)
    pollTimer = undefined
  }
  const pollOnce = async () => {
    if (stopped || !polling) return
    try { await poll() } catch { /* consumer reports REST errors */ }
    if (!stopped && polling) pollTimer = timers.setTimeout(pollOnce, pollIntervalMs)
  }
  const startPolling = () => {
    if (stopped || polling) return
    polling = true
    setState('polling')
    pollTimer = timers.setTimeout(pollOnce, 0)
  }
  const failed = () => {
    if (stopped) return
    socket = undefined
    attempts += 1
    if (attempts <= maxReconnects) {
      setState('reconnecting')
      reconnectTimer = timers.setTimeout(connect, reconnectDelay(attempts))
    } else startPolling()
  }
  function connect() {
    if (stopped) return
    if (typeof WebSocketImpl !== 'function') {
      startPolling()
      return
    }
    setState(attempts ? 'reconnecting' : 'connecting')
    try { socket = new WebSocketImpl(url) } catch { failed(); return }
    socket.onopen = () => {
      attempts = 0
      clearPolling()
      setState('connected')
    }
    socket.onmessage = (message) => {
      const event = parseBatchEvent(message.data, batchId)
      if (event) onEvent(event)
    }
    socket.onerror = () => socket?.close()
    socket.onclose = failed
  }

  return {
    start() {
      if (started || stopped) return
      started = true
      connect()
    },
    retry() {
      if (stopped) return
      if (reconnectTimer !== undefined) timers.clearTimeout(reconnectTimer)
      clearPolling()
      if (socket) {
        socket.onclose = null
        socket.onerror = null
        socket.close()
        socket = undefined
      }
      attempts = 0
      started = true
      connect()
    },
    stop() {
      if (stopped) return
      stopped = true
      if (reconnectTimer !== undefined) timers.clearTimeout(reconnectTimer)
      clearPolling()
      if (socket) {
        socket.onclose = null
        socket.onerror = null
        socket.close()
        socket = undefined
      }
      setState('stopped')
    },
    getState: () => state,
  }
}
