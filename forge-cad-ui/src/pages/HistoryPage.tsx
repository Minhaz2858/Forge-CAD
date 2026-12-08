import { useState } from 'react'
import { AlertTriangle, GitCompare, History, RotateCcw } from 'lucide-react'
import { useApp } from '../state/AppContext'
import { EmptyState, Modal, PageHeader, StatusBadge } from '../components/ui'
import type { Revision } from '../types'

export function HistoryPage() {
  const { revisions, activeProject, appendAudit } = useApp()
  const [compareOpen, setCompareOpen] = useState(false)
  const [restoreTarget, setRestoreTarget] = useState<Revision | null>(null)
  const [leftId, setLeftId] = useState(revisions[1]?.id ?? revisions[0]?.id ?? '')
  const [rightId, setRightId] = useState(revisions[0]?.id ?? '')
  const [notice, setNotice] = useState('')

  const left = revisions.find((revision) => revision.id === leftId)
  const right = revisions.find((revision) => revision.id === rightId)

  return (
    <div className="page">
      <PageHeader
        eyebrow={`Project / ${activeProject.name}`}
        title="Version history"
        description="Every accepted change stays traceable to its plan, command batch and verification result."
        actions={
          <button type="button" className="button secondary" onClick={() => setCompareOpen(true)} disabled={revisions.length < 2}>
            <GitCompare size={15} /> Compare revisions
          </button>
        }
      />

      {notice && <div className="inline-alert info"><History size={15} /> {notice}</div>}

      {revisions.length === 0 ? (
        <EmptyState title="No revisions" description="This project has no demo revision history." />
      ) : (
        <div className="timeline">
          {revisions.map((revision, index) => (
            <article key={revision.id} className="timeline-entry">
              <div className="timeline-rail">
                <span className={`timeline-node ${index === 0 ? 'is-latest' : ''}`} />
              </div>
              <div className="panel revision-card">
                <div className="revision-head">
                  <div>
                    <span className="revision-label">{revision.label}</span>
                    <StatusBadge status={revision.lifecycle} compact />
                    <StatusBadge status={revision.verification} compact />
                  </div>
                  <span className="revision-time">{new Date(revision.timestamp).toLocaleString('en-GB', {
                    day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit',
                  })}</span>
                </div>
                <p className="revision-summary">{revision.summary}</p>
                <div className="revision-meta">
                  <div><span>Author / agent</span><strong>{revision.author}</strong></div>
                  <div><span>Command batch</span><code>{revision.commandBatch}</code></div>
                  <div><span>Parent revision</span><code>{revision.parent}</code></div>
                  <div>
                    <span>Changed components</span>
                    <strong>{revision.changedComponents.join(', ')}</strong>
                  </div>
                </div>
                <div className="revision-actions">
                  <button
                    type="button"
                    className="button ghost small"
                    onClick={() => { setLeftId(revision.id); setRightId(revisions.find((item) => item.id !== revision.id)?.id ?? revision.id); setCompareOpen(true) }}
                    disabled={revisions.length < 2}
                  >
                    <GitCompare size={14} /> Compare
                  </button>
                  <button type="button" className="button secondary small" onClick={() => setRestoreTarget(revision)}>
                    <RotateCcw size={14} /> Restore
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {compareOpen && (
        <Modal
          title="Compare revisions"
          description="Baseline and candidate are selected here; no geometry diff is computed in the UI build."
          wide
          onClose={() => setCompareOpen(false)}
          footer={<button type="button" className="button primary" onClick={() => setCompareOpen(false)}>Close</button>}
        >
          <div className="compare-selects">
            <label className="field"><span>Baseline</span>
              <select value={leftId} onChange={(event) => setLeftId(event.target.value)}>
                {revisions.map((revision) => <option key={revision.id} value={revision.id}>{revision.label}</option>)}
              </select>
            </label>
            <label className="field"><span>Candidate</span>
              <select value={rightId} onChange={(event) => setRightId(event.target.value)}>
                {revisions.map((revision) => <option key={revision.id} value={revision.id}>{revision.label}</option>)}
              </select>
            </label>
          </div>
          <div className="table-scroll">
            <table className="data-table compact-table">
              <thead><tr><th>Field</th><th>{left?.label ?? '—'}</th><th>{right?.label ?? '—'}</th></tr></thead>
              <tbody>
                <tr><td>Lifecycle</td><td>{left?.lifecycle ?? '—'}</td><td>{right?.lifecycle ?? '—'}</td></tr>
                <tr><td>Author</td><td>{left?.author ?? '—'}</td><td>{right?.author ?? '—'}</td></tr>
                <tr><td>Command batch</td><td className="mono">{left?.commandBatch ?? '—'}</td><td className="mono">{right?.commandBatch ?? '—'}</td></tr>
                <tr><td>Changed components</td><td>{left?.changedComponents.join(', ') ?? '—'}</td><td>{right?.changedComponents.join(', ') ?? '—'}</td></tr>
                <tr><td>Verification</td><td><StatusBadge status={left?.verification ?? 'NOT_RUN'} compact /></td><td><StatusBadge status={right?.verification ?? 'NOT_RUN'} compact /></td></tr>
              </tbody>
            </table>
          </div>
          <div className="inline-alert">
            <AlertTriangle size={15} /> Entity references may not survive topology changes. Re-resolve targets before any write.
          </div>
        </Modal>
      )}

      {restoreTarget && (
        <Modal
          title={`Restore ${restoreTarget.label}?`}
          description="Controlled restore requires approval and a current document revision."
          onClose={() => setRestoreTarget(null)}
          footer={
            <>
              <button type="button" className="button ghost" onClick={() => setRestoreTarget(null)}>Cancel</button>
              <button
                type="button"
                className="button primary"
                onClick={() => {
                  appendAudit('RESTORE_REQUESTED', `${restoreTarget.id} · UI only, no revision restored`)
                  setNotice(`Restore of ${restoreTarget.label} was requested in the UI only. No revision was restored and no Fusion document was modified.`)
                  setRestoreTarget(null)
                }}
              >
                Request restore (UI only)
              </button>
            </>
          }
        >
          <div className="inline-alert">
            <AlertTriangle size={16} />
            No restore is performed. The desktop connector must verify the document, revision and approval before a write.
          </div>
          <div className="property-grid">
            <div><span>Revision</span><strong>{restoreTarget.label}</strong></div>
            <div><span>Parent</span><strong>{restoreTarget.parent}</strong></div>
            <div><span>Author</span><strong>{restoreTarget.author}</strong></div>
            <div><span>Verification</span><strong>{restoreTarget.verification}</strong></div>
          </div>
        </Modal>
      )}
    </div>
  )
}
