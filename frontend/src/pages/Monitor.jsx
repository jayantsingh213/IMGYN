import { useMemo } from 'react'
import { Activity, Check, Clock3, Cpu, HardDrive, Image, RefreshCw, Zap } from 'lucide-react'
import { Button, Card, EmptyState, PageHeading, ProgressBar, Select, StatusPill } from '../components/common/UI.jsx'
import { useAppState } from '../hooks/useAppState.js'
import { useBatchMonitor } from '../hooks/useBatchMonitor.js'
import { formatBytes } from '../utils/format.js'

export default function Monitor() {
  const { batches, activeBatch, setActiveBatchId, config, isLoading, apiError } = useAppState()
  const isActive = ['queued', 'processing'].includes(activeBatch?.status)
  const live = useBatchMonitor(activeBatch?.id, isActive)
  const batch = live.batch || activeBatch
  const files = batch?.images ?? []
  const completed = batch?.completed_images ?? 0
  const failed = batch?.failed_images ?? 0
  const pending = batch?.pending_images ?? 0
  const activeWorkers = batch?.processing_images ?? 0
  const maxWorkers = batch?.max_workers ?? config?.max_workers ?? 0
  const idleWorkers = Math.max(0, maxWorkers - activeWorkers)
  const reserved = batch?.reserved_bytes ?? 0
  const budget = batch?.memory_budget_bytes ?? config?.memory_budget_bytes ?? 0
  const averageSeconds = useMemo(() => {
    const values = files.map((image) => image.processing_duration_seconds).filter(Number.isFinite)
    return values.length ? `${(values.reduce((sum, value) => sum + value, 0) / values.length).toFixed(2)}s` : '—'
  }, [files])
  const processing = files.filter((image) => image.status === 'processing')
  const done = files.filter((image) => image.status === 'completed')
  const queued = files.filter((image) => image.status === 'pending')

  const connectionLabel = {
    connected: 'Live WebSocket', connecting: 'Connecting', reconnecting: 'Reconnecting', polling: 'REST polling fallback', idle: 'Select a batch',
  }[live.connectionStatus] || live.connectionStatus
  const displayedConnection = !isActive && batch ? (batch.status === 'completed' || batch.status === 'partially_failed' || batch.status === 'failed' ? 'Batch finished' : connectionLabel) : connectionLabel

  if (!activeBatch && !isLoading) return <div className="page-stack"><PageHeading eyebrow="LIVE MONITOR" title="Processing monitor" description="Live worker, queue, and memory status from the backend." /><Card><EmptyState icon={Activity} title={apiError ? 'Backend unavailable' : 'No batches yet'} description={apiError || 'Create an image batch to monitor its real processing status.'} /></Card></div>

  return <div className="page-stack">
    <PageHeading eyebrow="LIVE MONITOR" title="Processing monitor" description="Track batch progress, worker activity, FIFO admission, and memory reservations." action={<span className={`phase-badge connection-${live.connectionStatus}`}><span /> {displayedConnection}</span>} />
    {live.error && <div className="inline-alert" role="status">{live.error} {live.connectionStatus === 'polling' ? 'REST polling is active.' : ''}</div>}
    <div className="monitor-toolbar"><div className="monitor-batch-select"><span>Monitoring batch</span><Select value={activeBatch?.id ?? ''} onChange={(event) => setActiveBatchId(event.target.value)}>{batches.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</Select></div><div className="monitor-updated"><span className={live.connectionStatus === 'connected' ? 'live-dot' : 'connection-dot-muted'} />{live.connectionStatus === 'connected' ? 'Updates arrive in real time' : live.connectionStatus === 'polling' ? 'Polling backend every 2 seconds' : 'Connecting to backend updates'}</div><Button variant="secondary" size="sm" onClick={live.retry}><RefreshCw size={14} /> Reconnect</Button></div>
    {batch && <>
      <Card className="active-batch-card"><div className="active-batch-top"><div><div className="active-batch-id">BATCH {batch.batch_id} <span>·</span> CREATED {new Date(batch.created_at).toLocaleString()}</div><h2>{activeBatch?.name}</h2></div><StatusPill status={batch.status} /></div><div className="active-progress-row"><div><b>{completed}</b><span> completed · {failed} failed · {pending} pending</span></div><b>{batch.progress_percent ?? 0}%</b></div><ProgressBar value={batch.progress_percent ?? 0} /><div className="active-batch-foot"><span><Clock3 size={14} /> {batch.status === 'completed' ? 'Processing complete' : `${activeWorkers} images currently processing`}</span><span><Zap size={14} /> Average image time: {averageSeconds}</span></div></Card>
      <div className="monitor-stats-grid"><MonitorStat icon={Cpu} label="Active workers" value={`${activeWorkers} / ${maxWorkers}`} detail={`${idleWorkers} idle`} color="violet" /><MonitorStat icon={Clock3} label="Waiting for admission" value={batch.waiting_images ?? 0} detail={`${batch.admitted_images ?? 0} admitted · FIFO`} color="blue" /><MonitorStat icon={Check} label="Completed" value={completed} detail={`${batch.total_images} total images`} color="green" /><MonitorStat icon={HardDrive} label="Reserved memory" value={formatBytes(reserved)} detail={`${formatBytes(budget)} per-batch budget`} color="amber" /></div>
      <div className="monitor-panels"><Card className="workers-panel"><div className="card-header"><div><h2>Worker activity</h2><p>Actual image tasks currently assigned to the worker pool</p></div><span className={`small-live ${live.connectionStatus !== 'connected' ? 'muted-live' : ''}`}><span /> {live.connectionStatus === 'connected' ? 'LIVE' : 'STATUS'}</span></div><div className="worker-activity-list">{processing.map((file) => <WorkerRow key={file.image_id} image={file} active />)}{Array.from({ length: Math.max(0, Math.min(idleWorkers, 12)) }, (_, index) => <WorkerRow key={`idle-${index}`} index={index} />)}{!processing.length && !idleWorkers && <p className="monitor-empty">Worker data is not available yet.</p>}</div></Card>
        <Card className="queue-panel"><div className="card-header"><div><h2>Queue overview</h2><p>FIFO admission and processing states for this batch</p></div><span className="queue-count">{batch.total_images} files</span></div><div className="queue-visual"><QueueStage label="COMPLETED" count={completed} images={done.slice(-4)} icon={Check} /><div className="queue-flow"><span /><span /><span /></div><QueueStage label="PROCESSING" count={activeWorkers} images={processing} icon={Activity} /><div className="queue-flow"><span /><span /><span /></div><QueueStage label="PENDING" count={pending} images={queued.slice(0, 3)} icon={Clock3} /></div><div className="memory-budget-box"><div className="memory-budget-heading"><span><HardDrive size={14} /> In-flight original image data</span><b>{formatBytes(reserved)} <small>/ {formatBytes(budget)}</small></b></div><ProgressBar value={budget ? reserved / budget * 100 : 0} tone="amber" /><div className="memory-budget-foot"><span>Peak reserved: {formatBytes(batch.peak_reserved_bytes ?? 0)}</span><span>{budget ? Math.round(reserved / budget * 100) : 0}% used</span></div></div><div className="scheduler-caption">FIFO waiting count: {batch.waiting_images ?? 0}. Exact queue position is not exposed by the scheduler.</div></Card></div>
    </>}
  </div>
}

function MonitorStat({ icon: Icon, label, value, detail, color }) { return <Card className="monitor-stat"><span className={`stat-icon tone-${color}`}><Icon size={17} /></span><div><span>{label}</span><b>{value}</b><small>{detail}</small></div></Card> }
function WorkerRow({ image, active = false, index = 0 }) {
  return <div className={`worker-row ${active ? 'worker-row-active' : ''}`}><div className={`worker-mini-icon ${active ? 'busy' : ''}`}><Cpu size={16} /></div><div className="worker-row-main"><div><b>{active ? `Processing · image ${image.sequence_number + 1}` : `Worker slot ${String(index + 1).padStart(2, '0')}`}</b><span className={active ? 'worker-state-busy' : ''}>{active ? image.original_filename : 'Idle'}</span></div></div><span className="worker-row-time">{active ? image.processing_duration_seconds ? `${image.processing_duration_seconds}s` : 'Active' : '—'}</span></div>
}
function QueueStage({ label, count, images, icon: Icon }) {
  return <div className="queue-stage"><div className="queue-stage-head"><span>{label}</span><b>{count}</b></div><div className={`queue-stack ${label === 'COMPLETED' ? 'completed-stack' : label === 'PROCESSING' ? 'processing-stack' : 'pending-stack'}`}>{images.map((image) => <div key={image.image_id}><Icon size={14} /><span>{image.original_filename}</span></div>)}{!images.length && <small>{label === 'COMPLETED' ? 'Nothing completed yet' : label === 'PROCESSING' ? 'No active workers' : 'Queue is empty'}</small>}</div></div>
}
