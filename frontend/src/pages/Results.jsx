import { useMemo, useState } from 'react'
import { Archive, ArrowDownToLine, Check, FileImage, Image, Search, XCircle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button, Card, EmptyState, PageHeading, StatusPill } from '../components/common/UI.jsx'
import { useAppState } from '../hooks/useAppState.js'
import { useBatchMonitor } from '../hooks/useBatchMonitor.js'
import { batchZipUrl, imageResultUrl } from '../services/api.js'
import { formatBytes } from '../utils/format.js'

export default function Results() {
  const { batches, activeBatch, setActiveBatchId, isLoading } = useAppState()
  const live = useBatchMonitor(activeBatch?.id, ['queued', 'processing'].includes(activeBatch?.status))
  const batch = live.batch || activeBatch
  const [tab, setTab] = useState('all')
  const [query, setQuery] = useState('')
  const files = batch?.images ?? []
  const classified = useMemo(() => files.filter((image) => {
    const matchesTab = tab === 'all' || (tab === 'failed' ? image.status === 'failed' : image.status === 'completed')
    return matchesTab && image.original_filename.toLowerCase().includes(query.toLowerCase())
  }), [files, tab, query])
  const successes = files.filter((image) => image.status === 'completed')
  const failures = files.filter((image) => image.status === 'failed')
  const ready = ['completed', 'partially_failed', 'failed'].includes(batch?.status)

  if (!activeBatch && !isLoading) return <div className="page-stack"><PageHeading eyebrow="BATCH OUTPUT" title="Finished images" description="Processed files and any images that need another look." /><Card><EmptyState icon={FileImage} title="Nothing to show yet" description="Your processed images will be collected here after you run a batch." action={<Link className="button button-secondary button-sm" to="/new-batch">Start a batch</Link>} /></Card></div>

  return <div className="page-stack">
    <PageHeading eyebrow="BATCH OUTPUT" title="Finished images" description="The good files, the failed ones, and the details for both." action={<a className="button button-secondary" href={batch && ready && successes.length ? batchZipUrl(batch.batch_id) : undefined} aria-disabled={!batch || !ready || !successes.length} onClick={(event) => { if (!batch || !ready || !successes.length) event.preventDefault() }}><Archive size={16} /> Download ZIP</a>} />
    {live.error && <div className="inline-alert" role="status">{live.error}</div>}
    <div className="results-toolbar"><div className="result-batch-picker"><span>Batch</span><select value={activeBatch?.id ?? ''} onChange={(event) => setActiveBatchId(event.target.value)}>{batches.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></div><div className="results-summary"><span className="success-summary"><Check size={14} /> {successes.length} successful</span>{failures.length > 0 && <span className="failure-summary"><XCircle size={14} /> {failures.length} failed</span>}<span className="result-separator" /><span>{files.length} total</span><StatusPill status={batch?.status ?? 'queued'} /></div></div>
    <Card className="results-card"><div className="results-card-head"><div className="result-tabs"><button className={tab === 'all' ? 'result-tab-active' : ''} onClick={() => setTab('all')}>All images <span>{files.length}</span></button><button className={tab === 'success' ? 'result-tab-active' : ''} onClick={() => setTab('success')}>Successful <span>{successes.length}</span></button><button className={tab === 'failed' ? 'result-tab-active' : ''} onClick={() => setTab('failed')}>Failed <span>{failures.length}</span></button></div><label className="result-search"><Search size={15} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search images" /></label></div>
      {!classified.length ? <EmptyState icon={tab === 'failed' ? Check : Search} title={query ? 'No matching images' : tab === 'failed' ? 'No failed images' : files.length ? 'Waiting for results' : 'No images in this batch'} description={query ? 'Try another original filename.' : tab === 'failed' && !failures.length ? 'The backend has not reported any image failures.' : live.error || 'Image previews appear here as processing completes.'} /> : <div className="result-grid">{classified.map((image) => {
        const succeeded = image.status === 'completed'
        const resultUrl = succeeded ? imageResultUrl(batch.batch_id, image.image_id) : ''
        const format = image.output_filename?.split('.').pop()?.toUpperCase() || '—'
        return <article className={`result-tile ${image.status === 'failed' ? 'result-failed' : ''}`} key={image.image_id}><div className="result-image-wrap">{succeeded ? <img src={resultUrl} alt={`Processed ${image.original_filename}`} loading="lazy" /> : <div className="result-placeholder"><FileImage size={28} /></div>}<span className={`image-status-overlay ${image.status === 'failed' ? 'overlay-failed' : ''}`}>{image.status === 'failed' ? <><XCircle size={13} /> Failed</> : succeeded ? <><Check size={13} /> Processed</> : <><span className="mini-spinner" /> {image.status}</>}</span></div><div className="result-tile-body"><div className="result-name"><b title={image.original_filename}>{image.original_filename}</b><span>Original {formatBytes(image.original_size_bytes)} · Output {succeeded ? `${format} · ${formatBytes(image.output_size_bytes || 0)}` : 'not ready'}</span></div><a className={`icon-button download-icon ${!succeeded ? 'disabled-link' : ''}`} href={succeeded ? resultUrl : undefined} download={image.output_filename || undefined} aria-label={`Download processed ${image.original_filename}`} aria-disabled={!succeeded}><ArrowDownToLine size={16} /></a></div>{image.error_message && <div className="result-original-note result-error-note"><XCircle size={12} />{image.error_message}</div>}{!image.error_message && <div className="result-original-note"><Image size={12} />Sequence {image.sequence_number + 1}{image.processing_duration_seconds != null ? ` · ${image.processing_duration_seconds}s` : ''}</div>}</article>
      })}</div>}</Card>
  </div>
}
