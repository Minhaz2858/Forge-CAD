import { useCallback, useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  AlertTriangle, ChevronLeft, ChevronRight, ExternalLink, RefreshCw,
  Search, Star, X,
} from 'lucide-react'
import { api, type IsolationCapabilities, type IsolationReportPayload, type SimulationResultPayload, type NpcgeSessionPayload } from '../../api/client'
import { useApp } from '../../state/AppContext'
import type {
  CalculatedMetric, ConstraintFinding, EngineeringRecord,
  ImpactReport, ParameterDetail, ParameterRecord,
} from '../../types'

type TypeFilter = 'all' | 'user' | 'model' | 'sketch' | 'feature' | 'requirements'

const TYPE_LABELS: Record<TypeFilter, string> = {
  all: 'All',
  user: 'User Parameters',
  model: 'Model Parameters',
  sketch: 'Sketch Dimensions',
  feature: 'Feature Parameters',
  requirements: 'Engineering Requirements',
}

const STATUS_COLORS: Record<string, string> = {
  SYNCED: 'ok', MODIFIED_EXTERNALLY: 'warn', PENDING_MODIFICATION: 'warn',
  EXECUTING: 'info', FAILED: 'fail', STALE_REVISION: 'warn',
  UNSUPPORTED: 'faint', READ_ONLY: 'faint',
}

export function ParametersWorkbench({ onClose }: { onClose: () => void }) {
  const { activeProject, backendConnected } = useApp()
  const [typeFilter, setTypeFilter] = useState<TypeFilter>('all')
  const [query, setQuery] = useState('')
  const [component, setComponent] = useState('')
  const [unit, setUnit] = useState('')
  const [status, setStatus] = useState('')
  const [favoritesOnly, setFavoritesOnly] = useState(false)
  const [changedRecently, setChangedRecently] = useState(false)
  const [groupBy, setGroupBy] = useState('')
  const [page, setPage] = useState(1)
  const [listing, setListing] = useState<{ total: number; pageSize: number; items: ParameterRecord[]; groups: Record<string, ParameterRecord[]> | null; connection?: 'CONNECTED' | 'DISCONNECTED'; facets: { types: Record<string, number>; components: string[]; units: string[]; externalChanges: number } } | null>(null)
  const [metrics, setMetrics] = useState<CalculatedMetric[]>([])
  const [requirements, setRequirements] = useState<EngineeringRecord[]>([])
  const [selected, setSelected] = useState<ParameterDetail | null>(null)
  const [syncing, setSyncing] = useState(false)
  const [syncNote, setSyncNote] = useState<string | null>(null)
  const [editValue, setEditValue] = useState('')
  const [proposal, setProposal] = useState<{ blocked: boolean; findings: ConstraintFinding[] } | null>(null)
  const [impactReport, setImpactReport] = useState<ImpactReport | null>(null)
  const [impactLoading, setImpactLoading] = useState(false)
  const [applying, setApplying] = useState(false)
  const [applyNote, setApplyNote] = useState<string | null>(null)
  const [isolation, setIsolation] = useState<{
    capabilities: IsolationCapabilities | null
    simId: string | null
    report: IsolationReportPayload | null
    note: string | null
  }>({ capabilities: null, simId: null, report: null, note: null })
  const [results, setResults] = useState<SimulationResultPayload | null>(null)
  const [isolationBusy, setIsolationBusy] = useState(false)
  const [npcge, setNpcge] = useState<NpcgeSessionPayload | null>(null)
  const [npcgeBusy, setNpcgeBusy] = useState(false)

  const generateFromRequest = useCallback((requestText: string) => {
    setNpcgeBusy(true)
    api.cadGenerate(activeProject.id, requestText)
      .then((session) => {
        setNpcge(session)
        if (session.state === 'APPLIED_UNVERIFIED') {
          // verification runs server-side inside cad-generate; refresh the record
          api.cadGeneration(activeProject.id, session.sessionId).then(setNpcge).catch(() => undefined)
        }
      })
      .catch((e) => setNpcge({ sessionId: '', state: `GENERATION_FAILED: ${e?.message ?? e}` }))
      .finally(() => setNpcgeBusy(false))
  }, [activeProject.id])

  const editGeneratedParameter = useCallback((parameter: string, value: number) => {
    if (!npcge?.sessionId) return
    setNpcgeBusy(true)
    api.cadParametricEdit(activeProject.id, npcge.sessionId, parameter, value)
      .then(setNpcge)
      .finally(() => setNpcgeBusy(false))
  }, [activeProject.id, npcge?.sessionId])

  const loadIsolation = useCallback(() => {
    api.isolationCapabilities(activeProject.id)
      .then((capabilities) => setIsolation((prev) => ({ ...prev, capabilities, note: null })))
      .catch(() => setIsolation((prev) => ({ ...prev, capabilities: null })))
  }, [activeProject.id])

  useEffect(() => { loadIsolation() }, [loadIsolation])

  const createSimulationCopy = useCallback(() => {
    if (!selected) return
    setIsolationBusy(true)
    setResults(null)
    api.createSimulation(activeProject.id, [{
      name: selected.name, value: parseFloat(editValue) || 0, unit: selected.unit || 'mm',
    }])
      .then((sim) => Promise.all([
        api.isolationReport(activeProject.id, sim.simulationId),
        api.simulationReport(sim.simulationId),
      ]).then(([report, simReport]) => setIsolation((prev) => ({
        ...prev, simId: sim.simulationId, report,
        note: `Simulation ${sim.simulationId} · isolation ${sim.isolation.status} · geometry ${sim.geometryComparison?.status ?? '—'} · mass ${sim.massComparison?.status ?? '—'}`,
      })).then(() => setResults(simReport))))
      .catch((e) => setIsolation((prev) => ({ ...prev, note: `Simulation copy failed: ${e?.message ?? e}` })))
      .finally(() => setIsolationBusy(false))
  }, [activeProject.id, selected, editValue])

  const withSim = (action: (projectId: string, simId: string) => Promise<unknown>, done: (note: string) => void) => {
    if (!isolation?.simId) return
    setIsolationBusy(true)
    action(activeProject.id, isolation.simId)
      .then(() => api.isolationReport(activeProject.id, isolation.simId!)
        .then((report) => setIsolation((prev) => ({ ...prev, report, note: done('') }))))
      .catch((e) => setIsolation((prev) => ({ ...prev, note: `Action failed: ${e?.message ?? e}` })))
      .finally(() => setIsolationBusy(false))
  }

  const isolationBadge = (() => {
    const s = isolation.report?.copy?.isolationStatus ?? isolation.report?.isolationStatus
      ?? isolation.capabilities?.verdict
    if (s === 'ISOLATION_VERIFIED' || s === 'AVAILABLE_FOR_SIMULATION' || s === 'COPY_CAPABLE') {
      return { cls: 'ok', label: 'ISOLATION VERIFIED' }
    }
    if (s === 'ISOLATION_PARTIAL') return { cls: 'warn', label: 'PARTIALLY ISOLATED' }
    if (s === 'SOURCE_REVISION_STALE' || s === 'COPY_CREATION_FAILED' || s === 'ISOLATION_VERIFICATION_FAILED') {
      return { cls: 'fail', label: 'ISOLATION FAILED' }
    }
    if (s === 'COPY_UNAVAILABLE') return { cls: 'faint', label: 'ISOLATION UNAVAILABLE' }
    return { cls: 'faint', label: 'ISOLATION UNKNOWN' }
  })()

  const isolationBlocked = isolationBadge.cls !== 'ok'

  const load = useCallback(() => {
    api.parameters(activeProject.id, {
      type: typeFilter === 'requirements' ? undefined : typeFilter,
      q: query || undefined, component: component || undefined, unit: unit || undefined,
      status: status || undefined, favorites: favoritesOnly ? 'true' : undefined,
      changedRecently: changedRecently ? 'true' : undefined,
      groupBy: groupBy || undefined, page, pageSize: 100,
    }).then(setListing).catch(() => setListing(null))
    api.calculatedMetrics(activeProject.id).then(setMetrics).catch(() => setMetrics([]))
  }, [activeProject.id, typeFilter, query, component, unit, status, favoritesOnly, changedRecently, groupBy, page])

  useEffect(() => { load() }, [load])
  useEffect(() => { setPage(1) }, [typeFilter, query, component, unit, status, favoritesOnly, changedRecently])
  useEffect(() => {
    if (typeFilter !== 'requirements') return
    api.engineeringContext(activeProject.id)
      .then((payload) => setRequirements(payload.records.filter((r: EngineeringRecord) => r.category === 'requirement' || r.category === 'constraint')))
      .catch(() => setRequirements([]))
  }, [activeProject.id, typeFilter])

  const openDetail = (param: ParameterRecord) => {
    api.parameterDetail(param.id).then((detail) => {
      setSelected(detail)
      setEditValue(detail.evaluatedValue !== null ? String(detail.evaluatedValue) : '')
      setProposal(null)
      setImpactReport(null)
      setApplyNote(null)
    }).catch(() => setSelected(null))
  }

  const runSync = () => {
    setSyncing(true)
    setSyncNote(null)
    api.syncParameters(activeProject.id)
      .then((result) => {
        setSyncNote(result.synced
          ? `Synced from live Fusion — ${(result.report as { created?: number; updated?: number; unchanged?: number })?.created ?? 0} new, ${(result.report as { updated?: number })?.updated ?? 0} external change(s).`
          : result.reason || 'Fusion is not connected.')
        load()
      })
      .catch(() => setSyncNote('Sync failed.'))
      .finally(() => setSyncing(false))
  }

  const proposeChange = () => {
    if (!selected || !editValue) return
    const value = Number(editValue)
    if (!Number.isFinite(value) || value <= 0) return
    api.proposeParameterChange(activeProject.id, [{ name: selected.name, value, unit: selected.unit || 'mm' }])
      .then(setProposal)
      .catch(() => setProposal(null))
  }

  const runImpactAnalysis = () => {
    if (!selected || !editValue) return
    const value = Number(editValue)
    if (!Number.isFinite(value) || value <= 0) return
    setImpactLoading(true)
    setImpactReport(null)
    api.analyzeImpact(activeProject.id, [{ name: selected.name, value, unit: selected.unit || 'mm' }])
      .then(setImpactReport)
      .catch(() => setImpactReport(null))
      .finally(() => setImpactLoading(false))
  }

  const applyChange = () => {
    if (!selected || !editValue) return
    const value = Number(editValue)
    setApplying(true)
    setApplyNote(null)
    api.applyParameterChange(activeProject.id, [{ name: selected.name, value, unit: selected.unit || 'mm' }])
      .then((result) => {
        setApplyNote(result.executed
          ? `Applied to the live Fusion document (${result.mode}). ${result.verification ?? ''}`
          : result.reason || 'Not executed.')
        if (result.executed) { proposalRefClear(); load() }
      })
      .catch(() => setApplyNote('Execution failed.'))
      .finally(() => setApplying(false))
  }
  const proposalRefClear = () => setProposal(null)

  const totalPages = listing ? Math.max(1, Math.ceil(listing.total / listing.pageSize)) : 1
  const externalCount = listing?.facets.externalChanges ?? 0
  const connection = listing?.connection ?? 'DISCONNECTED'

  const groupedRows = useMemo(() => {
    if (!listing) return [] as [string, ParameterRecord[]][]
    if (listing.groups) return Object.entries(listing.groups)
    return [['', listing.items]]
  }, [listing])

  // Portal to <body>: escapes the outline panel's stacking context so the
  // workbench overlay covers the whole app surface.
  return createPortal(
    <div className="param-workbench" role="dialog" aria-label="Parameters workbench">
      <div className="pw-header">
        <div>
          <h2>Parameters</h2>
          <p>{activeProject.name} · {listing ? `${listing.total} parameter(s)` : 'loading…'}
            {externalCount > 0 && <span className="pw-external-chip">{externalCount} changed externally in Fusion</span>}
          </p>
        </div>
        <div className="pw-header-actions">
          <button type="button" className="button secondary" onClick={runSync} disabled={syncing || !backendConnected}>
            <RefreshCw size={13} className={syncing ? 'spin' : ''} /> Sync from Fusion
          </button>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close parameters workbench"><X size={16} /></button>
        </div>
      </div>
      {syncNote && <div className="pw-sync-note">{syncNote}</div>}
      {connection === 'DISCONNECTED' && (
        <div className="pw-connection-banner">
          <AlertTriangle size={13} /> Fusion <strong>DISCONNECTED</strong> — displayed values come from the
          last sync (or demo data) and are <strong>not live</strong>. Parameter modification is disabled until a
          Fusion session is connected.
        </div>
      )}

      <div className="pw-filters">
        <div className="pw-type-chips">
          {(Object.keys(TYPE_LABELS) as TypeFilter[]).map((id) => (
            <button key={id} type="button" className={`cat-chip ${typeFilter === id ? 'is-active' : ''}`} onClick={() => setTypeFilter(id)}>
              {TYPE_LABELS[id]}{id !== 'all' && id !== 'requirements' && listing ? ` (${listing.facets.types[id] ?? 0})` : ''}
            </button>
          ))}
        </div>
        {typeFilter !== 'requirements' && (
          <div className="pw-filter-row">
            <div className="search-field compact"><Search size={12} />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search name, expression, comment" />
            </div>
            <select value={component} onChange={(e) => setComponent(e.target.value)} aria-label="Filter by component">
              <option value="">All components</option>
              {listing?.facets.components.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <select value={unit} onChange={(e) => setUnit(e.target.value)} aria-label="Filter by unit">
              <option value="">All units</option>
              {listing?.facets.units.map((u) => <option key={u} value={u}>{u}</option>)}
            </select>
            <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
              <option value="">All statuses</option>
              {['SYNCED', 'MODIFIED_EXTERNALLY', 'FAILED', 'STALE_REVISION', 'UNSUPPORTED', 'READ_ONLY'].map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <select value={groupBy} onChange={(e) => setGroupBy(e.target.value)} aria-label="Group by">
              <option value="">No grouping</option>
              <option value="component">Group by component</option>
              <option value="feature">Group by feature</option>
              <option value="type">Group by type</option>
            </select>
            <button type="button" className={`cat-chip ${favoritesOnly ? 'is-active' : ''}`} onClick={() => setFavoritesOnly(!favoritesOnly)}><Star size={11} /> Favorites</button>
            <button type="button" className={`cat-chip ${changedRecently ? 'is-active' : ''}`} onClick={() => setChangedRecently(!changedRecently)}>Changed recently</button>
          </div>
        )}
      </div>

      <div className="pw-body">
        <div className="pw-table-wrap">
          {typeFilter === 'requirements' ? (
            requirements.length === 0
              ? <p className="ec-empty">No engineering requirement records. Requirements are stored as structured engineering records — never presented as native Fusion parameters.</p>
              : <table className="ec-table">
                  <thead><tr><th>Requirement</th><th>Category</th><th>Detail</th></tr></thead>
                  <tbody>
                    {requirements.map((r) => (
                      <tr key={r.id}><td><strong>{r.title}</strong>{r.demo && <span className="demo-tag">DEMO</span>}</td>
                        <td>{r.category}</td><td className="pw-req-detail">{r.detail}</td></tr>
                    ))}
                  </tbody>
                </table>
          ) : (
            <>
              {groupedRows.map(([groupKey, rows]) => (
                <div key={groupKey || 'flat'}>
                  {groupKey && <div className="pw-group-head">{groupKey} <small>({rows.length})</small></div>}
                  <table className="ec-table pw-table">
                    <thead>
                      <tr><th>Name</th><th>Value</th><th>Expression</th><th>Unit</th><th>Type</th><th>Component</th><th>Feature</th><th>Status</th></tr>
                    </thead>
                    <tbody>
                      {rows.map((param) => (
                        <tr key={param.id} className={selected?.id === param.id ? 'is-selected' : ''} onClick={() => openDetail(param)}>
                          <td className="mono">{param.favorite && <Star size={10} className="pw-star" />}{param.name}{param.source === 'DEMO' && <span className="demo-tag">DEMO</span>}</td>
                          <td className="mono">{param.evaluatedValue ?? '—'}</td>
                          <td className="mono pw-expr">{param.expression || '—'}</td>
                          <td>{param.unit || '—'}</td>
                          <td>{param.parameterType}</td>
                          <td>{param.componentPath || '—'}</td>
                          <td>{param.featureId || '—'}</td>
                          <td>
                            <span className={`pw-status ${STATUS_COLORS[param.syncStatus] ?? 'faint'}`}>{param.syncStatus}</span>
                            <span className={`pw-capability ${param.capability === 'READ_WRITE' ? 'rw' : param.capability === 'READ_ONLY' ? 'ro' : 'uns'}`}>{param.capability === 'READ_WRITE' ? 'R/W' : param.capability === 'READ_ONLY' ? 'R/O' : 'UNSUPPORTED'}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
              {listing && listing.total === 0 && (
                <p className="ec-empty">
                  No parameters recorded yet. Run <strong>Sync from Fusion</strong> while a Fusion session is connected.
                  Empty User Parameters does not mean the model has no parameters — model, sketch and feature
                  parameters are extracted too.
                </p>
              )}
              {listing && listing.total > listing.pageSize && (
                <div className="pw-pager">
                  <button type="button" className="button small" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={12} /> Prev</button>
                  <small>Page {page} of {totalPages}</small>
                  <button type="button" className="button small" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>Next <ChevronRight size={12} /></button>
                </div>
              )}
            </>
          )}
        </div>

        <div className="pw-detail">
          {!selected && (
            <div className="pw-detail-empty">
              <p className="ec-empty">Select a parameter to inspect its dependencies, linked requirements, change history and synchronization state.</p>
              {metrics.length > 0 && (
                <div>
                  <h4>Calculated metrics</h4>
                  <table className="ec-table">
                    <thead><tr><th>Metric</th><th>Value</th><th>Status</th><th>Source</th></tr></thead>
                    <tbody>
                      {metrics.map((m) => (
                        <tr key={m.id}><td>{m.name}</td><td className="mono">{Array.isArray(m.value) ? `[${m.value.join(', ')}]` : m.value} {m.unit}</td>
                          <td><span className={`pw-status ${m.status === 'COMPUTED' ? 'ok' : m.status === 'STALE' ? 'warn' : 'faint'}`}>{m.status}</span></td>
                          <td><small>{m.source}{m.revisionId ? ` · ${m.revisionId}` : ''}</small></td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
          {selected && (
            <div className="pw-detail-body">
              <div className="pw-detail-head">
                <h3 className="mono">{selected.name}</h3>
                <span className="pw-detail-chips">
                  <span className={`pw-origin ${selected.origin === 'DEMO' ? 'is-demo' : ''}`}>{selected.origin}</span>
                  <span className={`pw-capability ${selected.capability === 'READ_WRITE' ? 'rw' : selected.capability === 'READ_ONLY' ? 'ro' : 'uns'}`}>{selected.capability}</span>
                  <span className={`pw-status ${STATUS_COLORS[selected.syncStatus] ?? 'faint'}`}>{selected.syncStatus}</span>
                </span>
              </div>
              <div className="pw-facts">
                <p><span>Value</span><strong className="mono">{selected.evaluatedValue ?? '—'} {selected.unit}</strong></p>
                {selected.rawValue !== null && selected.rawValue !== selected.evaluatedValue && selected.evaluatedValue !== null && (
                  <p><span>Conversion</span><code className="pw-conversion">Fusion internal {selected.rawValue} {selected.rawUnit} = {selected.evaluatedValue} {selected.unit} (declared unit)</code></p>
                )}
                <p><span>Expression</span><code>{selected.expression || '—'}</code></p>
                <p><span>Type</span>{selected.parameterType} · {selected.nativeType}</p>
                <p><span>Component</span>{selected.componentPath || 'root'}</p>
                <p><span>Feature</span>{selected.featureId || '—'}</p>
                <p><span>Native ID</span><code>{selected.nativeId || '—'}</code></p>
                <p><span>Model</span>{selected.modelId || '—'} · rev {selected.revisionId || '—'}</p>
                <p><span>Last sync</span>{selected.lastSyncedAt ? new Date(selected.lastSyncedAt).toLocaleString() : '—'}</p>
                <p><span>Edit rights</span>{selected.capability === 'READ_WRITE' ? 'Editable (user parameter)' : `Not editable (${selected.capability})`}</p>
              </div>

              <DependencyGraph detail={selected} />

              {selected.dependencyEdges && selected.dependencyEdges.length > 0 && (
                <div className="pw-edges">
                  <h4>Dependency paths <small className="pw-source-note">source: {selected.dependencySource} — never LLM-invented</small></h4>
                  {selected.dependencyEdges.map((edge, i) => (
                    <p key={`${edge.direction}-${edge.from}-${edge.to}-${i}`} className="pw-edge">
                      <span className={`pw-edge-dir ${edge.direction}`}>{edge.direction === 'upstream' ? '↑' : '↓'}</span>
                      {edge.from} → <strong>{edge.to}</strong>
                      {edge.resolved
                        ? <span className="pw-edge-resolved">{edge.toComponent ? ` · ${edge.toComponent}` : ''} · L{edge.level}</span>
                        : <span className="pw-edge-unresolved">unresolved name (no matching record)</span>}
                    </p>
                  ))}
                </div>
              )}

              <div className="pw-links">
                <h4>Linked engineering requirements</h4>
                {selected.linkedRequirements.length === 0 && <p className="ec-empty">No requirement records reference this parameter (heuristic linkage).</p>}
                {selected.linkedRequirements.map((req) => (
                  <div key={req.id} className="pw-req-item"><strong>{req.title}</strong><small>{req.category} · <span className="pw-link-status">{req.status}</span></small><p>{req.detail}</p></div>
                ))}
              </div>

              {selected.capability === 'READ_WRITE' && selected.origin === 'LIVE_FUSION' && (
                <div className="pw-edit">
                  <h4>Propose change</h4>
                  <div className="pw-edit-row">
                    <input value={editValue} onChange={(e) => setEditValue(e.target.value)} aria-label="New value" />
                    <span className="pw-edit-unit">{selected.unit || 'mm'}</span>
                    <button type="button" className="button small" onClick={proposeChange} disabled={!backendConnected}>Check</button>
                    <button type="button" className="button small" onClick={runImpactAnalysis} disabled={impactLoading || !backendConnected}>
                      {impactLoading ? 'Analyzing…' : 'Impact'}
                    </button>
                    <button type="button" className="button small primary" onClick={applyChange} disabled={applying || !backendConnected || connection !== 'CONNECTED' || (proposal?.blocked ?? false)}>
                      Apply in Fusion
                    </button>
                  </div>
                  {connection !== 'CONNECTED' && <p className="ec-empty">Apply is disabled while Fusion is disconnected — values would not be written to any document.</p>}
                  {proposal && (
                    <div className={`pw-proposal ${proposal.blocked ? 'is-blocked' : ''}`}>
                      {proposal.blocked && <p><AlertTriangle size={12} /> Constraint violations — apply is blocked.</p>}
                      {proposal.findings.map((f) => (
                        <p key={f.parameter}>
                          <strong>{f.parameter}</strong> → {f.status}
                          {f.dependencies.length > 0 && ` · depends on ${f.dependencies.join(', ')}`}
                          {f.dependents.length > 0 && ` · drives ${f.dependents.join(', ')}`}
                          {f.violations.map((v) => ` · ${v.kind} ${v.bound}${v.unit}`).join('')}
                        </p>
                      ))}
                    </div>
                  )}
                  {applyNote && <div className="pw-apply-note">{applyNote}</div>}
                  {impactReport && (
                    <div className={`pw-impact ${impactReport.requirementEvaluation.blocked ? 'is-blocked' : ''}`}>
                      <h5>Engineering change impact <small className="pw-source-note">analysis {impactReport.analysisId} · graph rev {impactReport.graphRevision ?? '—'}</small></h5>
                      <div className="pw-impact-summary">
                        {Object.entries(impactReport.summary).map(([key, count]) => (
                          <span key={key} className="pw-impact-chip">{key.replace(/([A-Z])/g, ' $1').toLowerCase()}: <strong>{count}</strong></span>
                        ))}
                      </div>
                      {impactReport.propagation && impactReport.propagation.paths.length > 0 && (
                        <div className="pw-impact-paths">
                          {impactReport.propagation.paths.slice(0, 10).map((p, i) => (
                            <p key={i}>
                              <span className={`pw-edge-dir ${p.verification === 'VERIFIED' ? 'downstream' : 'upstream'}`}>{p.relation}</span>
                              {p.from.split(':').pop()} → {p.to.split(':').pop()}
                              {p.crossComponent && <em className="pw-edge-unresolved"> · cross-component</em>}
                              <small className="pw-edge-resolved"> {p.verification} · {p.source}</small>
                            </p>
                          ))}
                        </div>
                      )}
                      {impactReport.requirementEvaluation.findings.map((f) => (
                        <p key={f.parameter}>
                          <strong>{f.parameter}</strong> → {f.evaluationStatus ?? f.status}
                          {f.violations.length > 0 && ` — ${f.violations.map((v) => `${v.kind} ${v.bound}${v.unit}`).join(', ')}`}
                          {' ·'} structural analysis: {f.structuralAnalysis?.status}
                        </p>
                      ))}
                      {impactReport.simulation && (
                        <p className="pw-impact-sim"><small>{impactReport.simulation.mode} · isolated copy: {impactReport.simulation.isolatedCopy.status} — {impactReport.simulation.isolatedCopy.reason}</small></p>
                      )}
                      {impactReport.recommendedActions && impactReport.recommendedActions.length > 0 && (
                        <div className="pw-impact-actions">
                          {impactReport.recommendedActions.map((action, i) => <p key={i}>→ {action}</p>)}
                        </div>
                      )}
                    </div>
                  )}
                  <div className="pw-npcge">
                    <h4>Natural-language CAD generation</h4>
                    <div className="pw-edit-row">
                      <button type="button" className="button small"
                              onClick={() => selected && generateFromRequest(
                                `Create a rectangular mounting plate, ${Math.round((parseFloat(editValue) || 8) * 15)} mm long, 80 mm wide and 8 mm thick. Add four 9 mm through-holes arranged on a centered rectangular pattern with 90 mm spacing in X and 50 mm spacing in Y. Make all six dimensions editable.`)}
                              disabled={npcgeBusy || !backendConnected || !selected}>
                        Generate mounting plate
                      </button>
                    </div>
                    {npcge && (() => {
                      const v = npcge.verification
                      const st = npcge.state === 'VERIFIED' ? { cls: 'ok', label: 'GENERATION VERIFIED' }
                        : npcge.state === 'CORRECTION_REQUIRED' ? { cls: 'warn', label: 'CORRECTION REQUIRED' }
                        : npcge.state.startsWith('FAILED') ? { cls: 'fail', label: npcge.state }
                        : { cls: 'faint', label: npcge.state }
                      const intent = npcge.intent?.requirements ?? {}
                      return (
                        <div>
                          <p><span className={`pw-iso-badge ${st.cls}`}>{st.label}</span>
                            <small> · document {npcge.documentName ?? '—'} · {npcge.operationReceipts?.length ?? 0} operations executed</small></p>
                          {Object.keys(intent).length > 0 && (
                            <div className="pw-iso-facts">
                              <span>Requirements: {Object.entries(intent).filter(([k]) => k.endsWith('_mm') || k === 'holeCount').map(([k, val]) => `${k.replace('_mm', '')}=${String(val)}`).join(', ')}</span>
                              {(npcge.intent?.missingInformation?.length ?? 0) > 0 && (
                                <span>Missing: {npcge.intent?.missingInformation?.join('; ')}</span>
                              )}
                              {(npcge.plan?.assumptions?.length ?? 0) > 0 && (
                                <span>Assumptions: {npcge.plan?.assumptions?.join('; ')}</span>
                              )}
                            </div>
                          )}
                          {v && (
                            <div className="pw-iso-facts">
                              <span>Dimensions: {Object.entries(v.dimensionChecks ?? {}).map(([k, c]) => `${k} ${c.measured}mm ${c.status}`).join(' · ')}</span>
                              <span>Holes: {v.holeCheck?.measuredCount}/{v.holeCheck?.requiredCount} {v.holeCheck?.status} · Volume: expected {v.volumeCheck?.expected_mm3} vs measured {v.volumeCheck?.measured_mm3} mm³ {v.volumeCheck?.status}</span>
                              <span>Parameters verified: {v.parameterCheck?.verified ? 'yes' : 'no'} · Features healthy: {v.featureHealth?.allHealthy ? 'yes' : 'no'}</span>
                              <span>Evidence: {v.volumeCheck?.method ?? '—'}</span>
                            </div>
                          )}
                          {npcge.parameterVerification && (
                            <div className="pw-iso-facts">
                              <span>Parametric edit: {npcge.parameterVerification.requested} → {npcge.parameterVerification.actual} {npcge.parameterVerification.verified ? 'VERIFIED' : 'UNVERIFIED'}</span>
                            </div>
                          )}
                          <div className="pw-iso-actions">
                            <button type="button" className="button small" disabled={npcgeBusy || npcge.state !== 'VERIFIED'}
                                    onClick={() => editGeneratedParameter('PlateThickness', 10)}>
                              Change thickness to 10 mm
                            </button>
                          </div>
                        </div>
                      )
                    })()}
                  </div>
                  <div className="pw-isolation">
                    <h4>Simulation copy (document isolation)
                      <span className={`pw-iso-badge ${isolationBadge.cls}`}>{isolationBadge.label}</span>
                    </h4>
                    {isolation.capabilities && !isolation.capabilities.sourceSafe && (
                      <p className="pw-iso-blocked"><AlertTriangle size={12} /> {isolation.capabilities.reason}</p>
                    )}
                    <div className="pw-iso-facts">
                      <span>Original document: <strong>{isolation.capabilities?.document?.name ?? '—'}</strong></span>
                      <span>Simulation document: <strong>{isolation.report?.copy?.simulationDocumentId ?? '—'}</strong></span>
                      <span>Copy strategy: {isolation.report?.copy?.copyStrategy ?? '—'}</span>
                      <span>Structural preservation: {isolation.report?.copy?.structuralVerificationStatus ?? '—'}</span>
                      <span>Mutation isolation test: {isolation.report?.copy?.mutationTestStatus ?? '—'}</span>
                      <span>Linked components are classified before copy and write-protected in the simulation copy.</span>
                    </div>
                    <div className="pw-iso-actions">
                      <button type="button" className="button small" onClick={createSimulationCopy}
                              disabled={isolationBusy || !backendConnected || !selected}>
                        Create simulation copy
                      </button>
                      <button type="button" className="button small" onClick={() => withSim(
                        (p, s) => api.isolateSimulation(p, s), 'Copy re-created and re-verified.')}
                              disabled={isolationBusy || !isolation.simId}>
                        Retry isolation
                      </button>
                      <button type="button" className="button small" onClick={() => withSim(
                        (p, s) => api.isolationReport(p, s), 'Copy inspected.')}
                              disabled={isolationBusy || !isolation.simId}>
                        Inspect copy
                      </button>
                      <button type="button" className="button small" onClick={() => withSim(
                        (p, s) => api.closeSimulationCopy(p, s), 'Copy closed without saving.')}
                              disabled={isolationBusy || !isolation.simId}>
                        Close copy
                      </button>
                      <button type="button" className="button small" onClick={() => withSim(
                        (p, s) => api.discardSimulationCopy(p, s), 'Copy discarded.')}
                              disabled={isolationBusy || !isolation.simId}>
                        Discard copy
                      </button>
                    </div>
                    {isolation.note && <p className="pw-iso-note"><small>{isolation.note}</small></p>}
                    {isolationBlocked && (
                      <p className="pw-iso-blocked">
                        <AlertTriangle size={12} /> Simulation is blocked: no impact value is presented as
                        measured unless the badge reads ISOLATION VERIFIED. The original document is never modified.
                      </p>
                    )}
                    {results && results.report && (() => {
                      const r = results.report
                      const eir = r.engineeringImpactReport
                      const integrity = r.sourceIntegrityVerification?.status
                      const stateBadge = integrity === 'SOURCE_REVISION_STALE' || results.state === 'FAILED'
                        ? { cls: 'fail', label: 'SOURCE INTEGRITY FAILED' }
                        : r.isolation?.status === 'ISOLATION_VERIFIED'
                          ? { cls: 'ok', label: 'SIMULATION MEASURED' }
                          : { cls: 'warn', label: r.isolation?.status ?? results.state }
                      const bodies = r.geometryComparison?.bodyComparison?.bodies ?? []
                      const health = r.simulatedFeatureHealth?.healthCounts ?? {}
                      return (
                        <div className="pw-results">
                          <h4>Before / after simulation results
                            <span className={`pw-iso-badge ${stateBadge.cls}`}>{stateBadge.label}</span>
                          </h4>
                          <p className="pw-iso-facts"><span>Source rev {r.sourceRevision ?? '—'} · sim document {r.isolation?.copyDocument?.name ?? '—'} · state {results.state}</span></p>
                          <table className="pw-results-table">
                            <thead><tr><th>Parameter</th><th>Original</th><th>Simulated</th></tr></thead>
                            <tbody>
                              <tr>
                                <td>{eir?.changeRequest?.targetParameter ?? '—'}</td>
                                <td>{eir?.changeRequest?.originalValue ?? '—'} {eir?.changeRequest?.proposedValue?.split(' ')[1] ?? ''}</td>
                                <td>{eir?.changeRequest?.actualSimulatedValue ?? 'NOT VERIFIED'}</td>
                              </tr>
                            </tbody>
                          </table>
                          {r.massComparison?.assemblyComparison && (
                            <div className="pw-iso-facts">
                              <span>Assembly mass: {r.massComparison.assemblyComparison.assemblyMassBeforeKg} kg → <strong>{r.massComparison.assemblyComparison.assemblyMassAfterKg} kg</strong> ({r.massComparison.assemblyComparison.massDeltaKg} kg, {r.massComparison.assemblyComparison.massDeltaPercent ?? '—'}%)</span>
                              {r.massComparison.assemblyComparison.cogDisplacementCm != null && (
                                <span>Centre-of-gravity displacement: {r.massComparison.assemblyComparison.cogDisplacementCm} cm</span>
                              )}
                            </div>
                          )}
                          {bodies.length > 0 && (
                            <table className="pw-results-table">
                              <thead><tr><th>Body</th><th>ΔVolume (cm³)</th><th>ΔArea (cm²)</th><th>ΔFaces</th><th>Status</th></tr></thead>
                              <tbody>
                                {bodies.slice(0, 6).map((b, i) => (
                                  <tr key={i}>
                                    <td>{b.body}</td>
                                    <td>{b.volumeDelta_cm3 ?? '—'}</td>
                                    <td>{b.areaDelta_cm2 ?? '—'}</td>
                                    <td>{b.faceCountDelta ?? '—'}</td>
                                    <td>{b.status ?? '—'}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          )}
                          {Object.keys(health).length > 0 && (
                            <div className="pw-iso-facts">
                              <span>Feature health after recompute: {Object.entries(health).map(([k, v]) => `${k}: ${v}`).join(' · ')}</span>
                            </div>
                          )}
                          <div className="pw-iso-facts">
                            <span>Evidence: parameter write {eir?.verification?.parameterVerified ? 'VERIFIED (re-read on copy)' : 'NOT VERIFIED'} · geometry {r.geometryComparison?.status ?? '—'} · mass {r.massComparison?.status ?? '—'} · source integrity {integrity ?? '—'} · interference/clearance NOT_COMPUTED</span>
                          </div>
                          {(() => {
                            const sp = r.spatialIntelligence
                            if (!sp) return null
                            const intf = sp.interferencePairs ?? []
                            const clr = sp.clearanceResults ?? []
                            const unmatched = (sp.sourceToCopyMapping?.unmatched_source?.length ?? 0)
                              + (sp.sourceToCopyMapping?.unmatched_copy?.length ?? 0)
                            return (
                              <div className="pw-iso-facts">
                                <span><strong>Spatial intelligence</strong> · coverage: {sp.coverage?.bodiesExtracted ?? '—'} bodies / {sp.coverage?.occurrencesDiscovered ?? '—'} occurrences · write outcome: {sp.writeOutcome ?? '—'}</span>
                                {intf.length > 0 && (
                                  <span>Interference: {intf.map((p) => `${(p.pair ?? []).join('×')} ${p.classification}${p.contactType === 'ENGINEER_CONFIRMED_INTENT' ? ' (intended)' : ''}`).join(' · ')}</span>
                                )}
                                {clr.length > 0 && (
                                  <span>Clearance: {clr.map((c) => `${c.interfaceId}: ${c.baseline_mm ?? '—'}→${c.simulated_mm ?? '—'} mm (min ${c.requiredMin_mm ?? '—'}) ${c.classification}`).join(' · ')}</span>
                                )}
                                <span>Broad-phase candidates: {(sp.candidates?.simulated?.length ?? 0)} simulated / {(sp.candidates?.baseline?.length ?? 0)} baseline (POTENTIAL_INTERACTION) · unmatched entities: {unmatched}</span>
                                {sp.coverage?.complete === false && (
                                  <span className="pw-iso-blocked" style={{ display: 'inline' }}>Extraction incomplete — results are partial coverage.</span>
                                )}
                              </div>
                            )
                          })()}
                          {eir?.recommendations?.length ? (
                            <div className="pw-impact-actions">
                              {eir.recommendations.slice(0, 3).map((a, i) => <p key={i}>→ {a}</p>)}
                            </div>
                          ) : null}
                          <button type="button" className="button small" disabled={isolationBusy || !isolation.simId}
                                  onClick={() => withSim((p, s) => api.discardSimulationCopy(p, s), 'Simulation discarded.')}>
                            Discard simulation
                          </button>
                          <p className="pw-iso-note"><small>Approving changes on the original model is a separate workflow and is intentionally not offered here.</small></p>
                        </div>
                      )
                    })()}
                  </div>
                </div>
              )}
              {selected.capability !== 'READ_WRITE' && (
                <div className="pw-edit">
                  <h4>Execution</h4>
                  <p className="ec-empty">This record cannot enter the execution workflow: capability is <strong>{selected.capability}</strong>
                    {selected.origin === 'DEMO' && ' and origin is DEMO (demo records are never presented as real Fusion parameters)'}.
                  {selected.capability === 'READ_ONLY' && ' Derived and native model parameters are recomputed by Fusion from their owning expressions.'}</p>
                </div>
              )}
              {selected.capability === 'READ_WRITE' && selected.origin === 'DEMO' && (
                <div className="pw-edit">
                  <h4>Execution</h4>
                  <p className="ec-empty">This is a DEMO record — apply is permanently disabled.</p>
                </div>
              )}

              <div className="pw-history">
                <h4>Change history</h4>
                {selected.history.length === 0 && <p className="ec-empty">No recorded changes yet.</p>}
                {selected.history.map((h) => (
                  <div key={h.id} className="pw-history-item">
                    <p className="mono">{h.previousExpression ?? '—'} → <strong>{h.newExpression ?? '—'}</strong></p>
                    <small>{h.changedBy} · {new Date(h.at).toLocaleString()}{h.executionId ? ` · ${h.executionId}` : ''}</small>
                    {h.verification && <small className="pw-verification">{h.verification}</small>}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="pw-footnote">
        Values marked <span className="pw-status ok">SYNCED</span> were read from a connected Fusion session.
        When Fusion is disconnected, no parameter is presented as live. Editable user parameters apply
        through atomic Fusion execution — a frontend-only change is never reported as a real modification.
        <span className="pw-footnote-right"><ExternalLink size={11} /> Dependency data comes from the Fusion API, not from the LLM.</span>
      </div>
    </div>,
    document.body,
  )
}

function DependencyGraph({ detail }: { detail: ParameterDetail }) {
  const width = 300
  const rowH = 26
  const upCount = Math.max(detail.dependencies.length, 1)
  const downCount = Math.max(detail.dependents.length, 1)
  const height = Math.max(upCount, downCount) * rowH + 30
  const midY = height / 2
  const nodeY = (index: number, count: number) => 15 + index * rowH + (height - 30 - count * rowH) / 2
  return (
    <div className="pw-graph">
      <h4>Dependency graph</h4>
      {(detail.dependencies.length === 0 && detail.dependents.length === 0) ? (
        <p className="ec-empty">No Fusion-reported dependencies for this parameter.</p>
      ) : (
        <svg viewBox={`0 0 ${width} ${height}`} className="pw-graph-svg" role="img" aria-label="Parameter dependency graph">
          <text x="6" y="12" className="pw-graph-label">upstream</text>
          <text x={width - 6} y="12" textAnchor="end" className="pw-graph-label">downstream</text>
          {detail.dependencies.map((dep, i) => (
            <g key={dep}>
              <rect x={6} y={nodeY(i, upCount) - 9} rx={5} width={86} height={18} className="pw-graph-node" />
              <text x={49} y={nodeY(i, upCount) + 3} textAnchor="middle" className="pw-graph-text">{dep.slice(0, 13)}</text>
              <path d={`M92 ${nodeY(i, upCount)} C 130 ${nodeY(i, upCount)}, 130 ${midY}, 150 ${midY}`} className="pw-graph-edge" />
            </g>
          ))}
          <rect x={150} y={midY - 11} rx={6} width={100} height={22} className="pw-graph-center" />
          <text x={200} y={midY + 4} textAnchor="middle" className="pw-graph-text">{detail.name.slice(0, 15)}</text>
          {detail.dependents.map((dep, i) => (
            <g key={dep}>
              <path d={`M250 ${midY} C 270 ${midY}, 270 ${nodeY(i, downCount)}, ${width - 94} ${nodeY(i, downCount)}`} className="pw-graph-edge" />
              <rect x={width - 94} y={nodeY(i, downCount) - 9} rx={5} width={88} height={18} className="pw-graph-node" />
              <text x={width - 50} y={nodeY(i, downCount) + 3} textAnchor="middle" className="pw-graph-text">{dep.slice(0, 13)}</text>
            </g>
          ))}
        </svg>
      )}
    </div>
  )
}
