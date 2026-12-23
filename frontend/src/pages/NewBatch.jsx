import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, Check, FileImage, ImagePlus, Layers3, Plus, Settings2, Trash2, UploadCloud, X } from 'lucide-react'
import { Button, Card, Field, PageHeading, Select } from '../components/common/UI.jsx'
import { useAppState } from '../hooks/useAppState.js'
import { createId, formatBytes } from '../utils/format.js'
import { createBatch } from '../services/api.js'
import { buildTransformationConfig, inspectUploads } from '../utils/batchConfig.js'

export default function NewBatch() {
  const { pipeline, setActiveBatchId, config, refreshBatches, apiError } = useAppState()
  const [files, setFiles] = useState([]); const [name, setName] = useState(''); const [error, setError] = useState(''); const [drag, setDrag] = useState(false); const [starting, setStarting] = useState(false)
  const fileInput = useRef(null); const navigate = useNavigate()
  const addFiles = (list) => {
    setError('')
    const inspected = inspectUploads(list, config, files)
    if (inspected.exceedsLimit) { setError(`A batch can contain up to ${inspected.maxFiles} images.`); return }
    if (inspected.rejected.length) setError('Some files were skipped because their format is not allowed or they exceed the file-size limit.')
    setFiles((current) => [...current, ...inspected.accepted.map((file) => ({ file, id: createId(), name: file.name, size: file.size, format: file.type.split('/')[1].toUpperCase(), url: URL.createObjectURL(file) }))])
  }
  const removeFile = (id) => setFiles((current) => { const removed = current.find((item) => item.id === id); if (removed) URL.revokeObjectURL(removed.url); return current.filter((item) => item.id !== id) })
  const clearFiles = () => { files.forEach((item) => URL.revokeObjectURL(item.url)); setFiles([]); setError('') }
  const startBatch = async () => {
    if (!files.length) { setError('Add at least one image to create a batch.'); return }
    if (!config) { setError(apiError || 'Backend configuration is unavailable.'); return }
    setStarting(true)
    try {
      const transformations = buildTransformationConfig(pipeline)
      const created = await createBatch(files.map((item) => item.file), transformations, name)
      files.forEach((item) => URL.revokeObjectURL(item.url))
      setActiveBatchId(created.batch_id)
      await refreshBatches()
      navigate('/monitor')
    } catch (failure) {
      setError(failure.message || 'Batch could not be submitted.')
    } finally {
      setStarting(false)
    }
  }
  return <div className="page-stack">
    <PageHeading eyebrow="NEW RUN" title="Bring in a batch." description="Drop your source images in, then set the steps each one should take." action={<span className={`phase-badge ${config ? '' : 'connection-offline'}`}><span /> {config ? 'API connected' : 'API unavailable'}</span>} />
    <div className="wizard-steps"><Step n="01" label="Upload images" active /><div /><Step n="02" label="Choose pipeline" /><div /><Step n="03" label="Review & run" /></div>
    <div className="new-batch-layout"><div className="new-batch-main">
      <Card className={`upload-card ${drag ? 'upload-drag' : ''}`}><div className="section-title-row"><div><div className="section-title-icon"><UploadCloud size={17} /></div><div><h2>Upload files</h2><p>Upload up to {config?.max_files_per_batch ?? 50} images per batch</p></div></div><span className="file-count">{files.length} / {config?.max_files_per_batch ?? 50}</span></div>
        <div className="dropzone" onDragOver={(event) => { event.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={(event) => { event.preventDefault(); setDrag(false); addFiles(event.dataTransfer.files) }} onClick={() => fileInput.current?.click()} role="button" tabIndex={0} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); fileInput.current?.click() } }}><input ref={fileInput} type="file" accept="image/*" multiple hidden onChange={(event) => { addFiles(event.target.files); event.target.value = '' }} /><div className="upload-symbol"><ImagePlus size={22} /></div><b>Drop your images here, or <span>browse files</span></b><p>{config?.allowed_formats?.join(', ') || 'Supported image formats'} · Maximum {formatBytes(config?.max_upload_bytes ?? 20 * 1024 * 1024)} per file</p><span className="button button-secondary button-sm upload-choose-label" aria-hidden="true">Choose files</span></div>
        {error && <div className="inline-alert"><AlertTriangle size={15} />{error}</div>}
        {files.length > 0 && <><div className="file-list-heading"><b>Selected images <span>{files.length}</span></b><button className="text-button danger-text" onClick={clearFiles}><Trash2 size={14} /> Clear all</button></div><div className="upload-file-list">{files.map((item) => <div className="upload-file-row" key={item.id}><img src={item.url} alt="" /><div className="upload-file-details"><b title={item.name}>{item.name}</b><span>{formatBytes(item.size)} <i>·</i> {item.format}</span></div><span className="file-ready"><Check size={13} /> Ready</span><button className="icon-button danger-icon" onClick={() => removeFile(item.id)} aria-label={`Remove ${item.name}`}><X size={16} /></button></div>)}</div><div className="upload-total"><span>Total upload size</span><b>{formatBytes(files.reduce((sum, item) => sum + item.size, 0))}</b></div></>}
      </Card>
      <Card className="batch-options-card"><div className="section-title-row"><div><div className="section-title-icon"><Settings2 size={16} /></div><div><h2>Batch details</h2><p>Name this run and check the steps before it starts.</p></div></div></div><div className="batch-fields"><Field label="Batch name" hint="Optional. A short name makes this run easier to find later."><input className="input" placeholder="e.g. Spring product photos" value={name} onChange={(event) => setName(event.target.value)} maxLength={80} /></Field></div><button className="pipeline-summary" onClick={() => navigate('/pipeline')}><div className="pipeline-summary-icon"><Layers3 size={17} /></div><div><b>Steps in this run <span className="pipeline-step-count">{pipeline.filter((step) => step.enabled !== false).length}</span></b><span>{pipeline.filter((step) => step.enabled !== false).map((step) => step.type).join(' → ') || 'No transformations configured'}</span></div><ArrowRight size={15} /></button></Card>
    </div><aside className="batch-aside"><Card className="summary-card"><div className="summary-title"><FileImage size={17} /><h3>Before you run</h3></div><div className="summary-row"><span>Images selected</span><b>{files.length}</b></div><div className="summary-row"><span>Steps enabled</span><b>{pipeline.filter((step) => step.enabled !== false).length}</b></div><div className="summary-row"><span>Workers per batch</span><b>{config?.max_workers ?? '—'}</b></div><div className="summary-row"><span>Input budget</span><b>{config ? formatBytes(config.memory_budget_bytes) : '—'}</b></div><div className="summary-divider" /><div className="sim-callout"><span className="sim-callout-icon"><Layers3 size={14} /></span><p><b>What happens next</b><span>The API checks each file, then your steps run in order on the backend.</span></p></div><Button className="full-button" onClick={startBatch} disabled={starting || !config}>{starting ? 'Uploading and starting…' : <><Plus size={16} /> Start processing <ArrowRight size={15} /></>}</Button>{!files.length && <small className="button-hint">Choose images to continue</small>}</Card><div className="aside-help"><div><ImagePlus size={16} /><b>Want different output?</b></div><p>Change step order, dimensions, and output format in your pipeline.</p><button onClick={() => navigate('/pipeline')}>Review processing steps <ArrowRight size={13} /></button></div></aside></div>
  </div>
}

function Step({ n, label, active }) { return <div className={`wizard-step ${active ? 'step-active' : ''}`}><span>{n}</span>{label}</div> }
