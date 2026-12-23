import { ArrowUpRight, MoreHorizontal } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { StatusPill, ProgressBar } from './UI.jsx'
export default function BatchTable({ batches, onSelect }) {
  const navigate = useNavigate()
  return <div className="table-scroll"><table className="data-table"><thead><tr><th>Batch</th><th>Images</th><th>Progress</th><th>Status</th><th>Created</th><th /></tr></thead><tbody>{batches.map((batch) => <tr key={batch.id} onClick={() => { onSelect?.(batch.id); navigate('/monitor') }}><td><div className="batch-name-cell"><div className="batch-icon">▧</div><div><b>{batch.name}</b><small>{batch.id}</small></div></div></td><td>{batch.total_images ?? batch.images?.length ?? 0} files</td><td><div className="table-progress"><ProgressBar value={batch.progress_percent ?? batch.progress ?? 0} /><span>{batch.progress_percent ?? batch.progress ?? 0}%</span></div></td><td><StatusPill status={batch.status} /></td><td className="table-date">{batch.createdAt}</td><td><button className="icon-button tiny" aria-label={`Open ${batch.name}`}><ArrowUpRight size={15} /></button></td></tr>)}</tbody></table></div>
}
