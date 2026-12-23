import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react'
import Shell from './components/layout/Shell.jsx'
import { AppContext } from './hooks/useAppState.js'
import { initialPipeline } from './data/pipelineDefaults.js'
import { getConfig, listBatches } from './services/api.js'

const Dashboard = lazy(() => import('./pages/Dashboard.jsx'))
const NewBatch = lazy(() => import('./pages/NewBatch.jsx'))
const Pipeline = lazy(() => import('./pages/Pipeline.jsx'))
const Monitor = lazy(() => import('./pages/Monitor.jsx'))
const Results = lazy(() => import('./pages/Results.jsx'))
const Settings = lazy(() => import('./pages/Settings.jsx'))
const load = (Component) => <Suspense fallback={<div className="route-loading">Loading workspace…</div>}><Component /></Suspense>

function fromApi(batch) {
  return {
    ...batch,
    id: batch.batch_id,
    name: batch.name || `Batch ${batch.batch_id.slice(0, 8)}`,
    createdAt: new Date(batch.created_at).toLocaleString(),
    completed: batch.completed_images,
    failed: batch.failed_images,
    progress: batch.progress_percent,
    images: batch.images || [],
  }
}

export default function App() {
  const [batches, setBatches] = useState([])
  const [config, setConfig] = useState(null)
  const [activeBatchId, setActiveBatchId] = useState('')
  const [pipeline, setPipeline] = useState(initialPipeline)
  const [isLoading, setIsLoading] = useState(true)
  const [apiError, setApiError] = useState('')

  const refreshBatches = useCallback(async () => {
    try {
      const response = await listBatches()
      const next = response.map(fromApi)
      setBatches(next)
      setApiError('')
      setActiveBatchId((current) => current || next[0]?.id || '')
      return next
    } catch (error) {
      setApiError(error.message || 'Could not connect to the backend.')
      return []
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    getConfig().then((value) => { if (active) setConfig(value) }).catch((error) => { if (active) setApiError(error.message) })
    refreshBatches()
    const interval = window.setInterval(() => { refreshBatches() }, 5000)
    return () => { active = false; window.clearInterval(interval) }
  }, [refreshBatches])

  const activeBatch = useMemo(() => batches.find((batch) => batch.id === activeBatchId) || null, [batches, activeBatchId])
  const value = {
    batches, setBatches, pipeline, setPipeline, config,
    activeBatch, activeBatchId, setActiveBatchId, refreshBatches, isLoading, apiError,
  }
  return <AppContext.Provider value={value}><BrowserRouter><Routes><Route element={<Shell />}>
    <Route index element={load(Dashboard)} /><Route path="/new-batch" element={load(NewBatch)} /><Route path="/pipeline" element={load(Pipeline)} />
    <Route path="/monitor" element={load(Monitor)} /><Route path="/results" element={load(Results)} /><Route path="/settings" element={load(Settings)} />
    <Route path="*" element={<Navigate to="/" replace />} />
  </Route></Routes></BrowserRouter></AppContext.Provider>
}
