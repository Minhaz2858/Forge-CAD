import { useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, Expand, FileText, FlaskConical, Layers, RefreshCw, Search, SlidersHorizontal, Wrench } from 'lucide-react'
import { api } from '../../api/client'
import { useApp } from '../../state/AppContext'
import type { CalculatedMetric, EngineeringContextIdentity, EngineeringRecord, OperationRecord, ParameterRecord } from '../../types'
import { AssemblyBrowser } from './AssemblyBrowser'
import { ParametersWorkbench } from './ParametersWorkbench'

const TABS = [
  { id: 'model', label: 'Model', icon: Layers },
  { id: 'parameters', label: 'Parameters', icon: SlidersHorizontal },
  { id: 'operations', label: 'Operations', icon: Wrench },
  { id: 'intelligence', label: 'Intelligence', icon: FlaskConical },
  { id: 'knowledge', label: 'Knowledge', icon: FileText },
] as const

type TabId = (typeof TABS)[number]['id']

const CATEGORY_LABELS: Record<string, string> = {
  requirement: 'Requirements',
  constraint: 'Constraints',
  interface: 'Interfaces',
  material: 'Materials',
  analysis: 'Analysis',
  decision: 'Decisions',
  risk: 'Risks',
}

export function EngineeringContext({ onCollapse }: { onCollapse: () => void }) {
  const { activeProject, backendConnected } = useApp()
  const [tab, setTab] = useState<TabId>('model')
  const [records, setRecords] = useState<EngineeringRecord[]>([])
  const [context, setContext] = useState<EngineeringContextIdentity | null>(null)
  const [operations, setOperations] = useState<OperationRecord[]>([])
  const [persistedParams, setPersistedParams] = useState<ParameterRecord[]>([])
  const [persistedTotal, setPersistedTotal] = useState(0)
  const [metrics, setMetrics] = useState<CalculatedMetric[]>([])
  const [syncing, setSyncing] = useState(false)
  const [syncNote, setSyncNote] = useState<string | null>(null)
  const [workbenchOpen, setWorkbenchOpen] = useState(false)
  const [liveParams, setLiveParams] = useState<ParameterRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')
  const [categoryFilter, setCategoryFilter] = useState<string>('all')
  const [openRecord, setOpenRecord] = useState<string | null>(null)
  const [openOperation, setOpenOperation] = useState<string | null>(null)

  useEffect(() => {
    if (!backendConnected) return
    setLoading(true)
    Promise.all([
      api.engineeringContext(activeProject.id),
      api.operationsHistory(activeProject.id).catch(() => [] as OperationRecord[]),
      api.fusionLiveModel().catch(() => null),
      api.parameters(activeProject.id, { pageSize: 12 }).catch(() => null),
      api.calculatedMetrics(activeProject.id).catch(() => [] as CalculatedMetric[]),
    ])
      .then(([contextPayload, ops, live, params, mets]) => {
        setContext(contextPayload.context)
        setRecords(contextPayload.records)
        setOperations(ops)
        setPersistedParams(params?.items ?? [])
        setPersistedTotal(params?.total ?? 0)
        setMetrics(mets)
        const liveRows = (live?.parameterRows as { name?: string }[] | undefined) ?? []
        setLiveParams(liveRows.map((r) => ({
          id: `live-${r.name}`, projectId: activeProject.id, modelId: null, revisionId: null,
          parameterType: 'user' as const, nativeType: null, name: r.name ?? '',
          expression: null, evaluatedValue: null, unit: null, componentId: null,
          componentPath: null, featureId: null, dependencies: [], dependents: [],
          source: 'FUSION', editable: false, favorite: false, comment: null,
          syncStatus: 'SYNCED', lastSyncedAt: null, updatedAt: '',
        })))
      })
      .catch(() => setRecords([]))
      .finally(() => setLoading(false))
  }, [activeProject.id, backendConnected])

  // Live Fusion parameters arrive with the model state; merge them in.
  useEffect(() => {
    const handler = () => {
      api.fusionLiveModel().then((live) => {
        const liveRows = (live?.parameterRows as { name?: string }[] | undefined) ?? []
        setLiveParams(liveRows.map((r) => ({
          id: `live-${r.name}`, projectId: activeProject.id, modelId: null, revisionId: null,
          parameterType: 'user' as const, nativeType: null, name: r.name ?? '',
          expression: null, evaluatedValue: null, unit: null, componentId: null,
          componentPath: null, featureId: null, dependencies: [], dependents: [],
          source: 'FUSION', editable: false, favorite: false, comment: null,
          syncStatus: 'SYNCED', lastSyncedAt: null, updatedAt: '',
        })))
      }).catch(() => undefined)
    }
    window.addEventListener('forge:model-updated', handler)
    return () => window.removeEventListener('forge:model-updated', handler)
  }, [activeProject.id])

  const runParamSync = () => {
    setSyncing(true)
    setSyncNote(null)
    api.syncParameters(activeProject.id)
      .then((result) => {
        setSyncNote(result.synced
          ? 'Parameters synced from the live Fusion document.'
          : result.reason || 'Fusion is not connected — nothing was written.')
        return api.parameters(activeProject.id, { pageSize: 12 }).catch(() => null)
      })
      .then((params) => {
        if (params) { setPersistedParams(params.items); setPersistedTotal(params.total) }
      })
      .catch(() => setSyncNote('Sync failed.'))
      .finally(() => setSyncing(false))
  }

  const filteredRecords = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return records
      .filter((r) => categoryFilter === 'all' || r.category === categoryFilter)
      .filter((r) => !needle || r.title.toLowerCase().includes(needle) || r.detail.toLowerCase().includes(needle)
        || r.refs.some((ref) => ref.toLowerCase().includes(needle)))
  }, [records, categoryFilter, query])

  const filteredOps = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return operations.filter((op) => !needle || op.operation.toLowerCase().includes(needle)
      || (op.userRequest ?? '').toLowerCase().includes(needle))
  }, [operations, query])

  const filteredParams = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return persistedParams.filter((p) => !needle || p.name.toLowerCase().includes(needle))
  }, [persistedParams, query])

  return (
    <aside className="engineering-context" aria-label="Engineering Context">
      <div className="panel-heading ec-heading">
        <div>
          <h2>Engineering Context</h2>
          <p>{activeProject.name}</p>
        </div>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {context && <span className="context-id-chip" title={`Engineering Context ${context.id} · schema ${context.schemaVersion}`}>EC · v{context.contextVersion}</span>}
          <span className="demo-mini">{backendConnected ? (liveParams.length ? 'LIVE' : 'CONNECTED') : 'DEMO'}</span>
          <button type="button" className="outline-collapse" onClick={onCollapse} aria-label="Collapse engineering context" title="Collapse">
            ▸
          </button>
        </span>
      </div>

      <div className="ec-tabs" role="tablist">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={`ec-tab ${tab === id ? 'is-active' : ''}`}
            onClick={() => setTab(id)}
          >
            <Icon size={13} /> {label}
          </button>
        ))}
      </div>

      {tab !== 'model' && (
        <div className="ec-search">
          <Search size={13} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={tab === 'parameters' ? 'Search parameters' : tab === 'operations' ? 'Search operations' : 'Search records'}
            aria-label="Search engineering context"
          />
        </div>
      )}

      <div className="ec-body">
        {loading && tab !== 'model' ? (
          <p className="ec-empty">Loading engineering context…</p>
        ) : (
          <>
            {tab === 'model' && (
              <div className="ec-model-tab">
                <AssemblyBrowser />
              </div>
            )}

            {tab === 'parameters' && (
              <div className="ec-params">
                <div className="pw-compact-actions">
                  <button type="button" className="button small secondary" onClick={runParamSync} disabled={syncing || !backendConnected}>
                    <RefreshCw size={12} className={syncing ? 'spin' : ''} /> Sync
                  </button>
                  <button type="button" className="button small" onClick={() => setWorkbenchOpen(true)}>
                    <Expand size={12} /> Open workbench
                  </button>
                </div>
                {syncNote && <p className="pw-sync-note compact">{syncNote}</p>}
                {filteredParams.length === 0 ? (
                  <p className="ec-empty">
                    {persistedTotal === 0
                      ? 'No parameters synced yet. An empty User Parameters collection does not mean the model has no parameters — sync extracts model, sketch and feature parameters across all components. Imported STEP files without parametric history are reported as such.'
                      : 'No parameters match the search.'}
                  </p>
                ) : (
                  <>
                    <table className="ec-table">
                      <thead>
                        <tr><th>Parameter</th><th>Value</th><th>Type</th><th>Component</th><th>Status</th></tr>
                      </thead>
                      <tbody>
                        {filteredParams.map((param) => (
                          <tr key={param.id}>
                            <td className="mono">{param.name}{param.source === 'DEMO' && <span className="demo-tag">DEMO</span>}</td>
                            <td className="mono">{param.evaluatedValue ?? '—'} {param.unit ?? ''}</td>
                            <td>{param.parameterType}</td>
                            <td>{param.componentPath || 'root'}</td>
                            <td><span className={`pw-status ${param.syncStatus === 'SYNCED' ? 'ok' : param.syncStatus === 'MODIFIED_EXTERNALLY' ? 'warn' : 'faint'}`}>{param.syncStatus}</span></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {persistedTotal > persistedParams.length && (
                      <button type="button" className="text-button" onClick={() => setWorkbenchOpen(true)}>
                        Show all {persistedTotal} parameters →
                      </button>
                    )}
                  </>
                )}
                {metrics.length > 0 && (
                  <table className="ec-table pw-metrics">
                    <thead><tr><th>Metric</th><th>Value</th><th>Source</th></tr></thead>
                    <tbody>
                      {metrics.map((m) => (
                        <tr key={m.id}><td>{m.name}</td><td className="mono">{Array.isArray(m.value) ? `[${m.value.join(', ')}]` : m.value} {m.unit}</td><td><small>{m.source}</small></td></tr>
                      ))}
                    </tbody>
                  </table>
                )}
                <p className="ec-footnote">Parameters persist in the project Engineering Context with per-model isolation. Editing applies through atomic Fusion execution — a frontend-only change is never presented as a real modification. When Fusion is disconnected, nothing is displayed as live.</p>
              </div>
            )}

            {tab === 'operations' && (
              <div className="ec-operations">
                {filteredOps.length === 0 && (
                  <p className="ec-empty">No CAD operations recorded yet. Every executed command — typed or script — appears here chronologically with its receipt.</p>
                )}
                {filteredOps.map((op) => (
                  <div key={op.id} className={`operation-row ${op.status === 'COMPLETED' ? 'is-ok' : 'is-failed'}`}>
                    <button
                      type="button"
                      className="operation-head"
                      onClick={() => setOpenOperation((current) => (current === op.id ? null : op.id))}
                    >
                      {openOperation === op.id ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                      <span className={`op-status ${op.status === 'COMPLETED' ? 'ok' : 'fail'}`}>{op.status === 'COMPLETED' ? '✓' : '✕'}</span>
                      <div>
                        <strong>{op.operation}</strong>
                        <small>{op.userRequest ? `“${op.userRequest.slice(0, 60)}${op.userRequest.length > 60 ? '…' : ''}”` : '—'}</small>
                      </div>
                      <small>{new Date(op.at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}</small>
                    </button>
                    {openOperation === op.id && (
                      <div className="operation-details">
                        {op.planGoal && <p><span>Goal</span>{op.planGoal}</p>}
                        {op.approvalState && <p><span>Approval</span>{op.approvalState}</p>}
                        {op.revisionAfter && <p><span>Revision after</span>{op.revisionAfter}</p>}
                        {Object.keys(op.parameters ?? {}).length > 0 && (
                          <p><span>Parameters</span><code>{JSON.stringify(op.parameters).slice(0, 220)}</code></p>
                        )}
                        {op.errors.length > 0 && <p className="is-error"><span>Errors</span>{op.errors.join('; ')}</p>}
                        {op.snippet && <p><span>Generated code</span><code>{op.snippet.slice(0, 300)}…</code></p>}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {tab === 'intelligence' && (
              <div className="ec-intelligence">
                <div className="category-chips">
                  <button type="button" className={`cat-chip ${categoryFilter === 'all' ? 'is-active' : ''}`} onClick={() => setCategoryFilter('all')}>All</button>
                  {Object.entries(CATEGORY_LABELS).map(([id, label]) => (
                    <button key={id} type="button" className={`cat-chip ${categoryFilter === id ? 'is-active' : ''}`} onClick={() => setCategoryFilter(id)}>
                      {label} ({records.filter((r) => r.category === id).length})
                    </button>
                  ))}
                </div>
                {filteredRecords.filter((r) => r.category !== 'unknown').length === 0 && (
                  <p className="ec-empty">No records match. Engineering records carry source and provenance — demo fixtures are labelled.</p>
                )}
                {filteredRecords.map((record) => (
                  <div key={record.id} className={`record-card cat-${record.category}`}>
                    <button type="button" className="record-head" onClick={() => setOpenRecord((current) => (current === record.id ? null : record.id))}>
                      {openRecord === record.id ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                      <strong>{record.title}</strong>
                      <span className="record-category">{CATEGORY_LABELS[record.category] ?? record.category}</span>
                      {record.demo && <span className="demo-tag">DEMO</span>}
                    </button>
                    {openRecord === record.id && (
                      <div className="record-body">
                        <p>{record.detail}</p>
                        {record.refs.length > 0 && (
                          <div className="chip-row">
                            {record.refs.map((ref) => <span key={ref} className="chip">{ref}</span>)}
                          </div>
                        )}
                        <small>Provenance: {record.provenance}</small>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {tab === 'knowledge' && (
              <div className="ec-knowledge">
                <p className="ec-empty">
                  Project knowledge lives in <strong>Project resources</strong> — PDFs, specifications, datasheets and
                  BOM spreadsheets uploaded there are indexed and citable by the agent. Use the ＋ button in the
                  composer to add new documents; the agent retrieves relevant knowledge automatically when planning.
                </p>
              </div>
            )}
          </>
        )}
      </div>

      {workbenchOpen && <ParametersWorkbench onClose={() => setWorkbenchOpen(false)} />}
    </aside>
  )
}
