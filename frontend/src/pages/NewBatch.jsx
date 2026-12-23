import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, Check, FileImage, ImagePlus, Layers3, Loader2, Plus, Settings2, Trash2, UploadCloud, X } from 'lucide-react'
import { Button, Card, Field, PageHeading, Select } from '../components/common/UI.jsx'
import { useAppState } from '../hooks/useAppState.js'
import { createId, formatBytes } from '../utils/format.js'

export default function NewBatch() {
  const { pipeline, setBatches, setActiveBatchId, settings } = useAppState()
  const [files, setFiles] = useState([]); const [name, setName] = useState(''); const [error, setError] = useState(''); const [drag, setDrag] = useState(false); const [starting, setStarting] = useState(false)
  const fileInput = useRef(null); const navigate = useNavigate()
  const addFiles = (list) => {
    setError('')
    const accepted = Array.from(list).filter((file) => file.type.startsWith('image/'))
    if (accepted.length !== list.length) setError('Some files were skipped because they are not supported images.')
    const unique = accepted.filter((file) => !files.some((existing) => existing.name === file.name && existing.size === file.size))
    if (files.length + unique.length > 100) { setError('A batch can contain up to 100 images.'); return }
    setFiles((current) => [...current, ...unique.map((file) => ({ file, id: createId(), name: file.name, size: file.size, format: file.type.split('/')[1].toUpperCase(), url: URL.createObjectURL(file) }))])
  }
  const removeFile = (id) => setFiles((current) => { const removed = current.find((item) => item.id === id); if (removed) URL.revokeObjectURL(removed.url); return current.filter((item) => item.id !== id) })
  const clearFiles = () => { files.forEach((item) => URL.revokeObjectURL(item.url)); setFiles([]); setError('') }
  const startBatch = () => {
    if (!files.length) { setError('Add at least one image to create a batch.'); return }
    setStarting(true)
    const id = `B-${Math.floor(2500 + Math.random() * 7000)}`
    const batch = { id, name: name.trim() || `Untitled batch · ${new Date().toLocaleDateString()}`, createdAt: 'Just now', status: 'processing', images: files.map((item) => ({ ...item })), completed: 0, progress: 0, simulated: true }
    setBatches((current) => [batch, ...current]); setActiveBatchId(id)
    window.setTimeout(() => navigate('/monitor'), 350)
  }
  return <div className="page-stack">
    <PageHeading eyebrow="NEW BATCH" title="Prepare your images" description="Upload images, choose a pipeline, and start a simulated batch." action={<span className="phase-badge"><span /> Local preview mode</span>} />
    <div className="wizard-steps"><Step n="01" label="Upload images" active /><div /><Step n="02" label="Choose pipeline" /><div /><Step n="03" label="Review & run" /></div>
    <div className="new-batch-layout"><div className="new-batch-main">
      <Card className={`upload-card ${drag ? 'upload-drag' : ''}`}><div className="section-title-row"><div><div className="section-title-icon"><UploadCloud size={17} /></div><div><h2>Upload files</h2><p>Upload up to 100 images per batch</p></div></div><span className="file-count">{files.length} / 100</span></div>
        <div className="dropzone" onDragOver={(event) => { event.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={(event) => { event.preventDefault(); setDrag(false); addFiles(event.dataTransfer.files) }} onClick={() => fileInput.current?.click()} role="button" tabIndex={0} onKeyDown={(event) => event.key === 'Enter' && fileInput.current?.click()}><input ref={fileInput} type="file" accept="image/*" multiple hidden onChange={(event) => { addFiles(event.target.files); event.target.value = '' }} /><div className="upload-symbol"><ImagePlus size={22} /></div><b>Drop your images here, or <span>browse files</span></b><p>PNG, JPG, JPEG, WebP or GIF · Maximum 25 MB per file</p><Button variant="secondary" size="sm" onClick={(event) => { event.stopPropagation(); fileInput.current?.click() }}>Choose files</Button></div>
        {error && <div className="inline-alert"><AlertTriangle size={15} />{error}</div>}
        {files.length > 0 && <><div className="file-list-heading"><b>Selected images <span>{files.length}</span></b><button className="text-button danger-text" onClick={clearFiles}><Trash2 size={14} /> Clear all</button></div><div className="upload-file-list">{files.map((item) => <div className="upload-file-row" key={item.id}><img src={item.url} alt="" /><div className="upload-file-details"><b title={item.name}>{item.name}</b><span>{formatBytes(item.size)} <i>·</i> {item.format}</span></div><span className="file-ready"><Check size={13} /> Ready</span><button className="icon-button danger-icon" onClick={() => removeFile(item.id)} aria-label={`Remove ${item.name}`}><X size={16} /></button></div>)}</div><div className="upload-total"><span>Total upload size</span><b>{formatBytes(files.reduce((sum, item) => sum + item.size, 0))}</b></div></>}
      </Card>
      <Card className="batch-options-card"><div className="section-title-row"><div><div className="section-title-icon"><Settings2 size={16} /></div><div><h2>Batch details</h2><p>Give this batch a name and configure its processing.</p></div></div></div><div className="batch-fields"><Field label="Batch name" hint="A clear name makes it easier to find your results later."><input className="input" placeholder="e.g. Summer campaign assets" value={name} onChange={(event) => setName(event.target.value)} maxLength={80} /></Field><Field label="Transformation pipeline"><Select defaultValue="current"><option value="current">Current pipeline · {pipeline.length} steps</option><option value="none">No transformations</option></Select></Field></div><button className="pipeline-summary" onClick={() => navigate('/pipeline')}><div className="pipeline-summary-icon"><Layers3 size={17} /></div><div><b>Current pipeline</b><span>{pipeline.length ? pipeline.map((step) => step.type).join(' → ') : 'No transformations configured'}</span></div><ArrowRight size={15} /></button></Card>
    </div><aside className="batch-aside"><Card className="summary-card"><div className="summary-title"><FileImage size={17} /><h3>Batch summary</h3></div><div className="summary-row"><span>Images added</span><b>{files.length}</b></div><div className="summary-row"><span>Output format</span><b>{settings.format}</b></div><div className="summary-row"><span>Image quality</span><b>{settings.quality}%</b></div><div className="summary-row"><span>Worker limit</span><b>{settings.workers} workers</b></div><div className="summary-divider" /><div className="sim-callout"><span className="sim-callout-icon"><Loader2 size={14} /></span><p><b>Simulation only</b><span>Images won't be processed by the backend yet. Progress shown is illustrative.</span></p></div><Button className="full-button" onClick={startBatch} disabled={starting}>{starting ? 'Starting…' : <><Plus size={16} /> Create batch <ArrowRight size={15} /></>}</Button>{!files.length && <small className="button-hint">Add images to get started</small>}</Card><div className="aside-help"><div><ImagePlus size={16} /><b>Need to adjust your pipeline?</b></div><p>You can change the transformation order and settings before running.</p><button onClick={() => navigate('/pipeline')}>Open pipeline builder <ArrowRight size={13} /></button></div></aside></div>
  </div>
}

function Step({ n, label, active }) { return <div className={`wizard-step ${active ? 'step-active' : ''}`}><span>{n}</span>{label}</div> }
