import { useMemo } from 'react'
import { ArrowRight, ArrowUpRight, CheckCircle2, Clock3, Cpu, HardDrive, Image, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Card, EmptyState, PageHeading, ProgressBar } from '../components/common/UI.jsx'
import BatchTable from '../components/common/BatchTable.jsx'
import { useAppState } from '../hooks/useAppState.js'
import { formatBytes } from '../utils/format.js'

export default function Dashboard() {
  const { batches, setActiveBatchId, config, isLoading, apiError } = useAppState()
  const stats = useMemo(() => {
    const total = batches.reduce((sum, batch) => sum + batch.total_images, 0)
    const completed = batches.reduce((sum, batch) => sum + batch.completed_images, 0)
    const failed = batches.reduce((sum, batch) => sum + batch.failed_images, 0)
    const activeWorkers = batches.reduce((sum, batch) => sum + batch.processing_images, 0)
    const reserved = batches.reduce((sum, batch) => sum + (batch.reserved_bytes || 0), 0)
    const maxWorkers = (config?.max_workers || 0) * (config?.max_concurrent_batches || 1)
    const budget = (config?.memory_budget_bytes || 0) * (config?.max_concurrent_batches || 1)
    return { total, completed, failed, activeWorkers, maxWorkers, reserved, budget }
  }, [batches, config])
  const chartData = batches.slice().reverse().map((batch) => ({
    batch: batch.batch_id.slice(0, 8),
    images: batch.completed_images,
    name: batch.name,
  }))
  const terminal = stats.completed + stats.failed
  const successRate = terminal ? `${Math.round(stats.completed / terminal * 100)}%` : '—'

  return <div className="page-stack">
    <PageHeading eyebrow="BACKEND OVERVIEW" title="Image processing" description="Actual batch status and resource metrics from the backend." action={<Link className="button button-primary" to="/new-batch"><Plus size={17} /> Create batch</Link>} />
    {apiError && <div className="inline-alert" role="status">{apiError}</div>}
    <div className="stats-grid">
      <Stat icon={Image} label="Images submitted" value={stats.total.toLocaleString()} note={`${stats.completed.toLocaleString()} completed · ${stats.failed.toLocaleString()} failed`} tone="violet" />
      <Stat icon={CheckCircle2} label="Success rate" value={successRate} note={`${stats.completed.toLocaleString()} successful images`} tone="green" />
      <Stat icon={Cpu} label="Active workers" value={`${stats.activeWorkers} / ${stats.maxWorkers}`} note={`${Math.max(0, stats.maxWorkers - stats.activeWorkers)} idle across active batches`} tone="blue" />
      <Stat icon={HardDrive} label="Reserved input memory" value={formatBytes(stats.reserved)} note={`${formatBytes(stats.budget)} configured total capacity`} tone="amber" meter={stats.budget ? stats.reserved / stats.budget * 100 : 0} />
    </div>
    <div className="dashboard-grid">
      <Card className="chart-card"><div className="card-header"><div><h2>Completed images by batch</h2><p>Results from retained backend batches</p></div></div>{chartData.length ? <><div className="chart-key"><span /> Completed images <b>{stats.completed.toLocaleString()}</b><small>across listed batches</small></div><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}><defs><linearGradient id="chartFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#6557e8" stopOpacity={.18} /><stop offset="100%" stopColor="#6557e8" stopOpacity={0} /></linearGradient></defs><CartesianGrid vertical={false} stroke="#edf0f5" strokeDasharray="3 4" /><XAxis dataKey="batch" axisLine={false} tickLine={false} tick={{ fill: '#9299aa', fontSize: 12 }} dy={9} /><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: '#9299aa', fontSize: 11 }} /><Tooltip contentStyle={{ border: '1px solid #e8eaf0', borderRadius: 10 }} labelFormatter={(_, payload) => payload?.[0]?.payload?.name || 'Batch'} /><Area type="monotone" dataKey="images" name="Completed" stroke="#6759e8" strokeWidth={2.5} fill="url(#chartFill)" /></AreaChart></ResponsiveContainer></div></> : <EmptyState icon={Image} title={isLoading ? 'Loading backend batches' : 'No batch activity yet'} description={apiError || 'Create a batch to see actual processing results here.'} />}</Card>
      <Card className="worker-card"><div className="card-header"><div><h2>Backend capacity</h2><p>Configured workers and current reservations</p></div><Link to="/monitor" className="text-link">Monitor <ArrowUpRight size={14} /></Link></div><div className="worker-summary"><div className="worker-count">{stats.activeWorkers}<span> / {stats.maxWorkers}</span></div><span className="worker-running"><span /> Active image tasks</span></div><div className="capacity-facts"><div><span><Cpu size={14} /> Per batch</span><b>{config?.max_workers ?? '—'} workers</b></div><div><span><Clock3 size={14} /> Active batches</span><b>{batches.filter((batch) => ['queued', 'processing'].includes(batch.status)).length} / {config?.max_concurrent_batches ?? '—'}</b></div></div><div className="memory-overview"><div><span>Reserved input memory</span><b>{formatBytes(stats.reserved)} <small>/ {formatBytes(stats.budget)}</small></b></div><ProgressBar value={stats.budget ? stats.reserved / stats.budget * 100 : 0} /><small>Current reservations across active batches</small></div></Card>
    </div>
    <Card className="recent-card"><div className="card-header"><div><h2>Recent batches</h2><p>Processing status reported by the API</p></div><Link to="/results" className="text-link">View results <ArrowRight size={14} /></Link></div>{batches.length ? <BatchTable batches={batches.slice(0, 5)} onSelect={setActiveBatchId} /> : <EmptyState icon={Clock3} title={isLoading ? 'Loading batches' : 'No batches available'} description={apiError || 'Create an image batch to start processing.'} />}</Card>
  </div>
}

function Stat({ icon: Icon, label, value, note, tone, meter }) { return <Card className="stat-card"><div className="stat-top"><span className={`stat-icon tone-${tone}`}><Icon size={17} /></span></div><div className="stat-value">{value}</div><div className="stat-label">{label}</div><div className="stat-note">{note}</div>{meter !== undefined && <div className="stat-meter"><ProgressBar value={meter} tone="amber" /></div>}</Card> }
