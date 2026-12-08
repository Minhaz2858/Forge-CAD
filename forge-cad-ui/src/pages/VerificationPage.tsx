import { useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, Download, ShieldCheck, XCircle } from 'lucide-react'
import { useApp } from '../state/AppContext'
import { allowedVerificationStatuses } from '../data/demoData'
import { EmptyState, Modal, PageHeader, StatusBadge } from '../components/ui'
import type { VerificationCheck } from '../types'

const categories: VerificationCheck['category'][] = ['GEOMETRY', 'ASSEMBLY', 'PHYSICAL', 'CAE', 'MANUFACTURING']

export function VerificationPage() {
  const { checks, revisions, activeProject, appendAudit } = useApp()
  const [baseline, setBaseline] = useState(revisions[1]?.id ?? revisions[0]?.id ?? '')
  const [candidate, setCandidate] = useState(revisions[0]?.id ?? '')
  const [reviewer, setReviewer] = useState('')
  const [exportOpen, setExportOpen] = useState(false)

  const counts = useMemo(() => {
    const result: Record<string, number> = {}
    allowedVerificationStatuses.forEach((status) => { result[status] = 0 })
    checks.forEach((check) => { result[check.status] = (result[check.status] ?? 0) + 1 })
    return result
  }, [checks])

  const decide = (decision: string) => {
    appendAudit('REVIEW_DECISION', `${decision} · reviewer ${reviewer || 'unnamed'} · UI only`)
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow={`Project / ${activeProject.name}`}
        title="Verification"
        description="Geometry, assembly and physical checks are reported separately from engineering/CAE validation. Nothing passes without evidence."
        actions={
          <button type="button" className="button secondary" onClick={() => setExportOpen(true)}>
            <Download size={15} /> Export report
          </button>
        }
      />

      <div className="panel revision-compare">
        <div className="compare-field">
          <label htmlFor="baseline">Baseline revision</label>
          <select id="baseline" value={baseline} onChange={(event) => setBaseline(event.target.value)}>
            {revisions.map((revision) => <option key={revision.id} value={revision.id}>{revision.label} · {revision.lifecycle}</option>)}
          </select>
        </div>
        <div className="compare-arrow">→</div>
        <div className="compare-field">
          <label htmlFor="candidate">Candidate revision</label>
          <select id="candidate" value={candidate} onChange={(event) => setCandidate(event.target.value)}>
            {revisions.map((revision) => <option key={revision.id} value={revision.id}>{revision.label} · {revision.lifecycle}</option>)}
          </select>
        </div>
        <div className="compare-note">
          <AlertTriangle size={14} />
          No command receipt or solver output exists in this demo. Nothing here proves a design is safe.
        </div>
      </div>

      <div className="status-summary">
        {allowedVerificationStatuses.map((status) => (
          <div key={status} className={`status-summary-item tone-${status.toLowerCase()}`}>
            <strong>{counts[status] ?? 0}</strong>
            <span>{status.replace('_', ' ')}</span>
          </div>
        ))}
      </div>

      {checks.length === 0 ? (
        <EmptyState title="No verification checks" description="This project has no demo verification data." />
      ) : (
        <div className="verification-groups">
          {categories.map((category) => {
            const rows = checks.filter((check) => check.category === category)
            if (!rows.length) return null
            return (
              <section key={category} className="panel verification-group">
                <div className="panel-heading">
                  <div>
                    <h2>{category.replace('_', ' ')}</h2>
                    <p>{category === 'CAE'
                      ? 'Solver-dependent checks require materials, loads, boundary conditions and mesh settings.'
                      : 'Status vocabulary: PASSED, FAILED, WARNING, NOT_RUN, NOT_SUPPORTED, BLOCKED, INCONCLUSIVE.'}
                    </p>
                  </div>
                  {category === 'CAE' && <span className="demo-mini">NOT_SUPPORTED</span>}
                </div>
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Check</th><th>Status</th><th>Measured value</th><th>Method</th><th>Evidence</th><th>Limitations</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((check) => (
                        <tr key={check.id}>
                          <td><strong>{check.name}</strong></td>
                          <td><StatusBadge status={check.status} compact /></td>
                          <td>
                            {check.measured
                              ? <span className="measured"><strong>{check.measured}</strong> {check.unit && <small>{check.unit}</small>}{check.tolerance && <small> ±{check.tolerance}</small>}</span>
                              : <span className="row-muted">—</span>}
                          </td>
                          <td>{check.method}</td>
                          <td className="mono">{check.evidenceRefs.length ? check.evidenceRefs.join(', ') : '—'}</td>
                          <td className="limitations">{check.limitations.length ? check.limitations.join(' ') : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )
          })}
        </div>
      )}

      <div className="panel review-panel">
        <div>
          <ShieldCheck size={20} />
          <div>
            <h2>Engineer review</h2>
            <p>Acceptance is a human gate. This UI records only a local audit note.</p>
          </div>
        </div>
        <label className="field">
          <span>Reviewer</span>
          <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} placeholder="Name" />
        </label>
        <div className="review-actions">
          <button type="button" className="button primary" onClick={() => decide('ACCEPTED')} disabled={!reviewer.trim()}>
            <CheckCircle2 size={15} /> Accept result
          </button>
          <button type="button" className="button secondary" onClick={() => decide('CHANGES_REQUESTED')} disabled={!reviewer.trim()}>
            <XCircle size={15} /> Request changes
          </button>
        </div>
      </div>

      {exportOpen && (
        <Modal
          title="Export verification report"
          description="Report generation requires the backend verification record."
          onClose={() => setExportOpen(false)}
          footer={<button type="button" className="button primary" onClick={() => setExportOpen(false)}>Understood</button>}
        >
          <div className="inline-alert">
            <AlertTriangle size={16} />
            No PDF, JSON or audit export is produced in this UI build. The table shown is demo data only.
          </div>
        </Modal>
      )}
    </div>
  )
}
