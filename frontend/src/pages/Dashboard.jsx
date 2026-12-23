import { ArrowRight, ArrowUpRight, CheckCircle2, Clock3, Cpu, Image, Plus, Zap } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Card, PageHeading, ProgressBar } from '../components/common/UI.jsx'
import BatchTable from '../components/common/BatchTable.jsx'
import { useAppState } from '../hooks/useAppState.js'
import { activityData } from '../data/mockData.js'

export default function Dashboard() {
  const { batches, setActiveBatchId } = useAppState()
  const processed = batches.reduce((sum, batch) => sum + batch.completed, 0) + 12480
  const failed = batches.reduce((sum, batch) => sum + (batch.failed ?? 0), 1)
  return <div className="page-stack">
    <PageHeading eyebrow="MONDAY, DECEMBER 23" title="Good morning, Jayant" description="Here's what's happening with your image batches today." action={<Link className="button button-primary" to="/new-batch"><Plus size={17} /> Create batch</Link>} />
    <div className="simulation-banner"><span className="simulation-pulse" /><div><b>Preview environment</b><span>All numbers and job activity shown here are simulated. Backend processing is not connected yet.</span></div><span className="sim-tag">MOCK DATA</span></div>
    <div className="stats-grid">
      <Stat icon={Image} label="Images processed" value={processed.toLocaleString()} note="↑ 12.8% vs last week" tone="violet" />
      <Stat icon={CheckCircle2} label="Successful jobs" value="98.4%" note="12,284 completed" tone="green" />
      <Stat icon={Clock3} label="Active workers" value="3 / 8" note="5 workers available" tone="blue" />
      <Stat icon={Cpu} label="Memory utilization" value="68%" note="348 MB of 512 MB" tone="amber" meter={68} />
    </div>
    <div className="dashboard-grid">
      <Card className="chart-card"><div className="card-header"><div><h2>Processing activity</h2><p>Images processed over the last 7 days</p></div><button className="range-button">Last 7 days <span>⌄</span></button></div><div className="chart-key"><span /> Images processed <b>4,720</b><small>this week</small></div><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><AreaChart data={activityData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}><defs><linearGradient id="chartFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#6557e8" stopOpacity={.18} /><stop offset="100%" stopColor="#6557e8" stopOpacity={0} /></linearGradient></defs><CartesianGrid vertical={false} stroke="#edf0f5" strokeDasharray="3 4" /><XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: '#9299aa', fontSize: 12 }} dy={9} /><YAxis axisLine={false} tickLine={false} tick={{ fill: '#9299aa', fontSize: 11 }} tickFormatter={(value) => `${value}`} /><Tooltip contentStyle={{ border: '1px solid #e8eaf0', borderRadius: 10, boxShadow: '0 6px 22px #171b2b12' }} /><Area type="monotone" dataKey="images" stroke="#6759e8" strokeWidth={2.5} fill="url(#chartFill)" activeDot={{ r: 5, fill: '#6759e8', stroke: '#fff', strokeWidth: 2 }} /></AreaChart></ResponsiveContainer></div></Card>
      <Card className="worker-card"><div className="card-header"><div><h2>Worker activity</h2><p>Current simulated capacity</p></div><Link to="/monitor" className="text-link">Details <ArrowUpRight size={14} /></Link></div><div className="worker-summary"><div className="worker-count">3<span>/8</span></div><span className="worker-running"><span /> Running</span></div><div className="worker-grid">{Array.from({ length: 8 }, (_, i) => <div className={`worker-tile ${i < 3 ? 'worker-busy' : ''}`} key={i}><Cpu size={15} /><span>Worker {String(i + 1).padStart(2, '0')}</span><small>{i < 3 ? 'Processing' : 'Idle'}</small></div>)}</div><div className="memory-overview"><div><span>Memory budget</span><b>348 <small>/ 512 MB</small></b></div><ProgressBar value={68} /><small>Simulated in-flight memory</small></div></Card>
    </div>
    <Card className="recent-card"><div className="card-header"><div><h2>Recent batches</h2><p>Your latest image processing activity</p></div><Link to="/results" className="text-link">View results <ArrowRight size={14} /></Link></div><BatchTable batches={batches.slice(0, 4)} onSelect={setActiveBatchId} /></Card>
    <div className="tip-strip"><div className="tip-icon"><Zap size={17} /></div><p><b>Make your workflow faster</b><span>Save your favorite transformation sequence as a pipeline preset to reuse it next time.</span></p><Link to="/pipeline">Build a pipeline <ArrowRight size={14} /></Link></div>
  </div>
}

function Stat({ icon: Icon, label, value, note, tone, meter }) { return <Card className="stat-card"><div className="stat-top"><span className={`stat-icon tone-${tone}`}><Icon size={17} /></span><button className="icon-button tiny" aria-label={`More about ${label}`}><ArrowUpRight size={14} /></button></div><div className="stat-value">{value}</div><div className="stat-label">{label}</div><div className="stat-note">{note}</div>{meter !== undefined && <div className="stat-meter"><ProgressBar value={meter} tone="amber" /></div>}</Card> }
