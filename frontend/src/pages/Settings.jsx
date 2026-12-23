import { Cpu, HardDrive, Image, Info, Layers3, ShieldCheck } from 'lucide-react'
import { Card, EmptyState, PageHeading } from '../components/common/UI.jsx'
import { useAppState } from '../hooks/useAppState.js'
import { formatBytes } from '../utils/format.js'

export default function Settings() {
  const { config, apiError } = useAppState()
  return <div className="page-stack">
    <PageHeading eyebrow="BACKEND CONFIGURATION" title="Settings" description="Read-only runtime limits currently supplied by the FastAPI service." />
    {apiError && <div className="inline-alert" role="status">{apiError}</div>}
    {!config ? <Card><EmptyState icon={Info} title="Configuration unavailable" description={apiError || 'Waiting for the backend configuration endpoint.'} /></Card> : <>
      <div className="simulation-banner compact"><Info size={16} /><div><b>Managed by backend environment</b><span>These values are actual service limits. Change the backend environment and restart the server to update them.</span></div></div>
      <div className="settings-layout"><div className="settings-main">
        <Card className="settings-card"><div className="settings-card-heading"><span className="settings-heading-icon"><Cpu size={17} /></span><div><h2>Workers and batch queue</h2><p>Concurrency limits configured by the backend process.</p></div></div><div className="settings-field-grid"><ConfigValue label="Maximum image workers per batch" value={config.max_workers} env="IMGYN_MAX_WORKERS" /><ConfigValue label="Concurrent batches" value={config.max_concurrent_batches} env="IMGYN_MAX_CONCURRENT_BATCHES" /><ConfigValue label="Queued batch capacity" value={config.max_queued_batches} env="IMGYN_MAX_QUEUED_BATCHES" /><ConfigValue label="Memory reservation per batch" value={formatBytes(config.memory_budget_bytes)} env="IMGYN_MEMORY_BUDGET_BYTES" /></div></Card>
        <Card className="settings-card"><div className="settings-card-heading"><span className="settings-heading-icon settings-indigo"><Image size={17} /></span><div><h2>Upload validation</h2><p>Limits applied before batches enter processing.</p></div></div><div className="settings-field-grid"><ConfigValue label="Maximum upload size per image" value={formatBytes(config.max_upload_bytes)} env="IMGYN_MAX_UPLOAD_BYTES" /><ConfigValue label="Maximum images per batch" value={config.max_files_per_batch} env="IMGYN_MAX_FILES_PER_BATCH" /><ConfigValue label="Maximum decoded pixels" value={config.max_image_pixels.toLocaleString()} env="IMGYN_MAX_IMAGE_PIXELS" /><ConfigValue label="Allowed formats" value={config.allowed_formats.join(', ')} env="IMGYN_ALLOWED_FORMATS" /></div></Card>
      </div><aside className="settings-aside"><Card className="settings-summary"><div className="settings-summary-icon"><ShieldCheck size={18} /></div><h3>Runtime behavior</h3><p>Resources are bounded within this backend process.</p><div className="config-summary-list"><div><span><Layers3 size={14} /> Total live batch capacity</span><b>{config.max_concurrent_batches + config.max_queued_batches}</b></div><div><span><HardDrive size={14} /> Storage</span><b>Temporary files</b></div><div><span><Info size={14} /> Persistence</span><b>In memory</b></div></div><div className="settings-summary-note"><Info size={14} /><span>Job state is cleared when the backend restarts. Memory reservation is an input-data admission limit, not an operating-system RAM guarantee.</span></div></Card></aside></div>
    </>}
  </div>
}

function ConfigValue({ label, value, env }) {
  return <div className="backend-config-value"><span>{label}</span><b>{value}</b><small>{env}</small></div>
}
