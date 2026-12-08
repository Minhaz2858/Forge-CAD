import { useEffect, useState } from 'react'
import { ScrollText, Terminal } from 'lucide-react'
import { useApp } from '../state/AppContext'
import { api } from '../api/client'
import { PageHeader, StatusBadge } from '../components/ui'
import type { RunSummary, RunTrace } from '../types'

function statusToneFor(status: string): string {
  if (['COMPLETED', 'AWAITING_APPROVAL', 'APPROVED'].includes(status)) return 'REGISTERED'
  if (['CLARIFICATION_REQUIRED'].includes(status)) return 'NOT_CONFIGURED'
  return 'NOT_CONFIGURED'
}

export function RunLogPage() {
  const { activeProject, backendConnected } = useApp()
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [trace, setTrace] = useState<RunTrace | null>(null)
  const [openCall, setOpenCall] = useState<string | null>(null)

  useEffect(() => {
    if (!backendConnected) return
    api.listRuns(activeProject.id)
      .then((items) => {
        setRuns(items)
        setSelected((current) => current ?? items[0]?.id ?? null)
      })
      .catch(() => setRuns([]))
  }, [activeProject.id, backendConnected])

  useEffect(() => {
    if (!selected || !backendConnected) return
    api.runTrace(selected).then(setTrace).catch(() => setTrace(null))
  }, [selected, backendConnected])

  return (
    <div className="page">
      <PageHeader
        eyebrow="Observability"
        title="Run log"
        description="Every agent run, state transition and function call — the complete execution record, including what was sent to Fusion and what came back."
      />

      {!backendConnected && (
        <div className="inline-alert">
          <ScrollText size={16} />
          <span>Run history requires the local backend.</span>
        </div>
      )}

      <div className="runlog-grid">
        <section className="panel runlog-list">
          <div className="panel-heading">
            <div><h2>Runs</h2><p>{activeProject.name}</p></div>
            <ScrollText size={17} />
          </div>
          <div className="runlog-items">
            {runs.length === 0 && <p className="llm-note">No runs recorded yet for this project.</p>}
            {runs.map((run) => (
              <button
                key={run.id}
                type="button"
                className={`runlog-item ${selected === run.id ? 'is-active' : ''}`}
                onClick={() => { setSelected(run.id); setTrace(null) }}
              >
                <span className="runlog-item-top">
                  <StatusBadge status={statusToneFor(run.status)} compact />
                  <small>{new Date(run.createdAt).toLocaleString('en-GB')}</small>
                </span>
                <span className="runlog-item-msg">{run.message}</span>
                <span className="runlog-item-meta">
                  {run.status} · {run.functionCalls.total} function call{run.functionCalls.total === 1 ? '' : 's'}
                  {run.functionCalls.total > run.functionCalls.ok ? ` · ${run.functionCalls.total - run.functionCalls.ok} failed` : ''}
                </span>
              </button>
            ))}
          </div>
        </section>

        <section className="panel runlog-detail">
          <div className="panel-heading">
            <div><h2>Execution trace</h2><p>{trace ? trace.run.id : 'Select a run'}</p></div>
            <Terminal size={17} />
          </div>
          {!trace ? (
            <p className="llm-note">{selected ? 'Loading trace…' : 'Choose a run on the left to inspect its full execution record.'}</p>
          ) : (
            <div className="runlog-trace">
              <div className="trace-section">
                <h4>State transitions</h4>
                {trace.events.map((event, index) => (
                  <div key={index} className="trace-line">
                    <small>{new Date(event.at).toLocaleTimeString('en-GB')}</small>
                    <strong>{event.state}</strong>
                    <span>{event.message}</span>
                  </div>
                ))}
              </div>

              {trace.plan && (
                <div className="trace-section">
                  <h4>Plan · {trace.plan.approvalState}</h4>
                  <p className="trace-goal">{trace.plan.goal}</p>
                  <div className="trace-chips">
                    {trace.plan.requirements.map((req) => (
                      <span key={req.id ?? req.type} className="trace-chip">{req.type} = {req.value}{req.unit ? ` ${req.unit}` : ''}</span>
                    ))}
                  </div>
                </div>
              )}

              <div className="trace-section">
                <h4>Function calls ({trace.functionCalls.length})</h4>
                {trace.functionCalls.length === 0 && <p className="llm-note">No function calls were executed for this run.</p>}
                {trace.functionCalls.map((call) => (
                  <div key={call.id} className={`function-call ${call.ok ? 'is-ok' : 'is-failed'}`}>
                    <button type="button" className="function-call-head" onClick={() => setOpenCall((current) => (current === call.id ? null : call.id))}>
                      <StatusBadge status={call.ok ? 'COMPLETED' : 'FAILED'} compact />
                      <code>{call.operation}</code>
                      <small>{new Date(call.at).toLocaleTimeString('en-GB')}</small>
                    </button>
                    {openCall === call.id && (
                      <div className="function-call-body">
                        <div className="trace-json">
                          <h5>Request (typed envelope)</h5>
                          <pre>{JSON.stringify(call.request, null, 2)}</pre>
                        </div>
                        <div className="trace-json">
                          <h5>Response (full receipt)</h5>
                          <pre>{JSON.stringify(call.response, null, 2)}</pre>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {trace.audit.length > 0 && (
                <div className="trace-section">
                  <h4>Audit entries</h4>
                  {trace.audit.map((entry, index) => (
                    <div key={index} className="trace-line">
                      <small>{new Date(entry.at).toLocaleTimeString('en-GB')}</small>
                      <strong>{entry.action}</strong>
                      <span>{entry.detail}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
