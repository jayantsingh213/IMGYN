import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Suspense, lazy, useEffect, useMemo, useState } from 'react'
import Shell from './components/layout/Shell.jsx'
import { AppContext } from './hooks/useAppState.js'
import { initialBatches, initialPipeline, defaultSettings } from './data/mockData.js'

const Dashboard = lazy(() => import('./pages/Dashboard.jsx'))
const NewBatch = lazy(() => import('./pages/NewBatch.jsx'))
const Pipeline = lazy(() => import('./pages/Pipeline.jsx'))
const Monitor = lazy(() => import('./pages/Monitor.jsx'))
const Results = lazy(() => import('./pages/Results.jsx'))
const Settings = lazy(() => import('./pages/Settings.jsx'))
const load = (Component) => <Suspense fallback={<div className="route-loading">Loading workspace…</div>}><Component /></Suspense>

export default function App() {
  const [batches, setBatches] = useState(initialBatches)
  const [pipeline, setPipeline] = useState(initialPipeline)
  const [settings, setSettings] = useState(defaultSettings)
  const [activeBatchId, setActiveBatchId] = useState(initialBatches[0].id)
  useEffect(() => {
    const timer = window.setInterval(() => setBatches((current) => current.map((batch) => {
      if (batch.status !== 'processing') return batch
      const completed = Math.min(batch.images.length, batch.completed + Math.max(1, Math.ceil(batch.images.length / 8)))
      const done = completed >= batch.images.length
      return { ...batch, completed, status: done ? 'completed' : 'processing', progress: done ? 100 : Math.round((completed / batch.images.length) * 100) }
    })), 1800)
    return () => window.clearInterval(timer)
  }, [])
  const activeBatch = useMemo(() => batches.find((batch) => batch.id === activeBatchId) ?? batches[0], [batches, activeBatchId])
  const value = { batches, setBatches, pipeline, setPipeline, settings, setSettings, activeBatch, activeBatchId, setActiveBatchId }
  return <AppContext.Provider value={value}><BrowserRouter><Routes><Route element={<Shell />}>
    <Route index element={load(Dashboard)} /><Route path="/new-batch" element={load(NewBatch)} /><Route path="/pipeline" element={load(Pipeline)} />
    <Route path="/monitor" element={load(Monitor)} /><Route path="/results" element={load(Results)} /><Route path="/settings" element={load(Settings)} />
    <Route path="*" element={<Navigate to="/" replace />} />
  </Route></Routes></BrowserRouter></AppContext.Provider>
}
