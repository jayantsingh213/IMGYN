import { useCallback, useEffect, useRef, useState } from 'react'
import { batchWebSocketUrl, getBatch } from '../services/api.js'
import { createBatchConnection, reduceBatchEvent } from '../services/batchEvents.js'

export function useBatchMonitor(batchId, realtime = true) {
  const [batch, setBatch] = useState(null)
  const [connectionStatus, setConnectionStatus] = useState(batchId ? 'connecting' : 'idle')
  const [error, setError] = useState('')
  const connectionRef = useRef(null)

  useEffect(() => {
    if (!batchId) {
      setBatch(null)
      setConnectionStatus('idle')
      setError('')
      return undefined
    }
    let disposed = false
    const refresh = async () => {
      try {
        const snapshot = await getBatch(batchId)
        if (!disposed) {
          setBatch(snapshot)
          setError('')
        }
      } catch (failure) {
        if (!disposed) setError(failure.message || 'Could not load batch status.')
      }
    }
    setBatch(null)
    setError('')
    refresh()
    if (!realtime) {
      setConnectionStatus('idle')
      return () => { disposed = true }
    }
    const connection = createBatchConnection({
      batchId,
      url: batchWebSocketUrl(batchId),
      onState: (state) => { if (!disposed) setConnectionStatus(state) },
      onEvent: (event) => {
        if (disposed) return
        setBatch((current) => reduceBatchEvent(current || { images: [] }, event))
      },
      poll: refresh,
    })
    connectionRef.current = connection
    connection.start()
    return () => {
      disposed = true
      connection.stop()
      if (connectionRef.current === connection) connectionRef.current = null
    }
  }, [batchId, realtime])

  const retry = useCallback(() => connectionRef.current?.retry(), [])
  return { batch, connectionStatus, error, retry }
}
