import { useMemo, useRef, useState, type DragEvent } from 'react'
import {
  AlertTriangle, CheckCircle2, FileSpreadsheet, FileText, Image as ImageIcon,
  Layers, RefreshCw, Search, UploadCloud,
} from 'lucide-react'
import { useApp } from '../state/AppContext'
import { EmptyState, PageHeader, StatusBadge } from '../components/ui'
import type { ProjectResource } from '../types'

const accepted = '.f3d,.step,.stp,.pdf,.docx,.xlsx,.csv,.dwg,.txt,.md,.png,.jpg,.webp'

function resourceIcon(resource: ProjectResource) {
  if (resource.kind === 'CAD') return <Layers size={16} />
  if (resource.kind === 'TABLE') return <FileSpreadsheet size={16} />
  if (resource.kind === 'IMAGE') return <ImageIcon size={16} />
  return <FileText size={16} />
}

export function ResourcesPage() {
  const { resources, addResource, retryResource, activeProject } = useApp()
  const [query, setQuery] = useState('')
  const [kind, setKind] = useState<'ALL' | ProjectResource['kind']>('ALL')
  const [dragging, setDragging] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const visible = useMemo(() => {
    const term = query.trim().toLowerCase()
    return resources.filter((resource) => {
      const matchesKind = kind === 'ALL' || resource.kind === kind
      const matchesQuery = !term || resource.filename.toLowerCase().includes(term) || resource.uploader.toLowerCase().includes(term)
      return matchesKind && matchesQuery
    })
  }, [resources, query, kind])

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragging(false)
    Array.from(event.dataTransfer.files).forEach(addResource)
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow={`Project / ${activeProject.name}`}
        title="Project resources"
        description="Upload drawings, requirements and BOMs. Once indexed, they become citable evidence the agent must use before proposing a change."
        actions={
          <button type="button" className="button primary" onClick={() => inputRef.current?.click()}>
            <UploadCloud size={16} /> Upload files
          </button>
        }
      />

      <input
        ref={inputRef}
        type="file"
        multiple
        accept={accepted}
        className="visually-hidden"
        onChange={(event) => {
          Array.from(event.target.files ?? []).forEach(addResource)
          event.target.value = ''
        }}
        aria-label="Upload project resources"
      />

      <div
        className={`dropzone ${dragging ? 'is-dragging' : ''}`}
        onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <UploadCloud size={26} />
        <div>
          <strong>Drop files here or choose files</strong>
          <p>F3D, STEP/STP, PDF, DOCX, XLSX, CSV, DWG, TXT, MD, PNG, JPG, WEBP</p>
        </div>
        <button type="button" className="button secondary" onClick={() => inputRef.current?.click()}>Browse files</button>
      </div>

      <div className="toolbar">
        <label className="search-field">
          <Search size={16} />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search resources" aria-label="Search resources" />
        </label>
        <select className="select-field" value={kind} onChange={(event) => setKind(event.target.value as typeof kind)} aria-label="Filter by resource type">
          <option value="ALL">All types</option>
          <option value="CAD">CAD</option>
          <option value="DOCUMENT">Documents</option>
          <option value="TABLE">Tables</option>
          <option value="DRAWING">Drawings</option>
          <option value="IMAGE">Images</option>
        </select>
        <span className="toolbar-count">{visible.length} of {resources.length} resources</span>
      </div>

      <div className="panel table-panel">
        {visible.length === 0 ? (
          <EmptyState
            title={resources.length === 0 ? 'No resources in this project' : 'No resources match this filter'}
            description={resources.length === 0
              ? 'Upload a requirement document or CAD reference to begin building evidence for this project.'
              : 'Try another search term or resource type.'}
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>File</th>
                  <th>Type</th>
                  <th>Size</th>
                  <th>Uploader</th>
                  <th>Revision</th>
                  <th>Processing</th>
                  <th>Uploaded</th>
                  <th aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {visible.map((resource) => (
                  <tr key={resource.id}>
                    <td>
                      <div className="file-cell">
                        <span className="file-icon">{resourceIcon(resource)}</span>
                        <div>
                          <strong>{resource.filename}</strong>
                          <small>{resource.detail ?? resource.extension}</small>
                        </div>
                      </div>
                    </td>
                    <td><span className="kind-chip">{resource.kind}</span></td>
                    <td>{resource.sizeLabel}</td>
                    <td>{resource.uploader}</td>
                    <td><span className="mono">{resource.revision}</span></td>
                    <td><StatusBadge status={resource.status} compact /></td>
                    <td>{new Date(resource.uploadedAt).toLocaleDateString('en-GB', { day: '2-digit', month: 'short' })}</td>
                    <td>
                      {resource.status === 'FAILED' ? (
                        <button type="button" className="text-button danger" onClick={() => retryResource(resource.id)}>
                          <RefreshCw size={13} /> Retry
                        </button>
                      ) : resource.status === 'INDEXED' ? (
                        <span className="row-ok"><CheckCircle2 size={14} /> Searchable</span>
                      ) : (
                        <span className="row-muted">Queued</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {resources.some((resource) => resource.status === 'FAILED') && (
        <div className="inline-alert">
          <AlertTriangle size={16} />
          <span>Failed ingestion is visible and retryable. The original file is retained; no parser is run in this UI build.</span>
        </div>
      )}
    </div>
  )
}
