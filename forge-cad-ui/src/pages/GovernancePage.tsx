import { useEffect, useState } from 'react'
import { AlertTriangle, Bot, Lock, ShieldCheck } from 'lucide-react'
import { useApp } from '../state/AppContext'
import { api } from '../api/client'
import { PageHeader, StatusBadge } from '../components/ui'
import type { AutonomyMode, LlmSettingsStatus } from '../types'

const modes: { id: AutonomyMode; title: string; description: string }[] = [
  { id: 'READ_ONLY', title: 'Read-only', description: 'Inspection and questions only. All CAD writes are blocked.' },
  { id: 'ASK_BEFORE_EDITS', title: 'Ask before edits', description: 'Default. Plan, then explicit approval bound to plan and command hashes.' },
  { id: 'AUTO_ALLOWLISTED', title: 'Auto (allowlisted)', description: 'Plans containing only allowlisted operations (sketch, extrude, holes, fillet, parameters, reads) execute immediately without manual approval. Anything outside the allowlist still waits for you.' },
]

const roles = [
  { role: 'Project Owner', read: true, plan: true, approve: true, write: true, restore: true, admin: false },
  { role: 'Engineer', read: true, plan: true, approve: false, write: true, restore: false, admin: false },
  { role: 'Reviewer / Team Lead', read: true, plan: false, approve: true, write: false, restore: true, admin: false },
  { role: 'Read-only Collaborator', read: true, plan: false, approve: false, write: false, restore: false, admin: false },
  { role: 'Organization Admin', read: true, plan: false, approve: false, write: false, restore: false, admin: true },
]

function mark(value: boolean) {
  return value ? <span className="perm-yes">✓</span> : <span className="perm-no">—</span>
}

function LlmSettingsCard() {
  const { backendConnected } = useApp()
  const [status, setStatus] = useState<LlmSettingsStatus | null>(null)
  const [baseUrl, setBaseUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [model, setModel] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!backendConnected) return
    api.getLlmSettings()
      .then((payload) => {
        setStatus(payload)
        setBaseUrl(payload.source === 'settings' ? payload.baseUrl : '')
        setModel(payload.source === 'settings' && payload.model ? payload.model : 'gpt-4o-mini')
      })
      .catch(() => setStatus(null))
  }, [backendConnected])

  const save = () => {
    if (!baseUrl.trim() || !apiKey.trim()) {
      setNotice('Base URL and API key are both required.')
      return
    }
    setBusy(true)
    api.saveLlmSettings(baseUrl.trim(), apiKey.trim(), model.trim() || 'gpt-4o-mini')
      .then((payload) => {
        setStatus(payload)
        setApiKey('')
        setBaseUrl(payload.baseUrl)
        setModel(payload.model || 'gpt-4o-mini')
        setNotice('Saved. The agent planner now uses this endpoint for requirement interpretation.')
      })
      .catch((error: Error) => setNotice(`Rejected: ${error.message}`))
      .finally(() => setBusy(false))
  }

  const clear = () => {
    setBusy(true)
    api.clearLlmSettings()
      .then((payload) => {
        setStatus(payload)
        setBaseUrl('')
        setModel('gpt-4o-mini')
        setNotice(payload.configured
          ? 'Cleared. Falling back to server environment configuration.'
          : 'Cleared. The agent uses the built-in deterministic planner until an endpoint is configured.')
      })
      .catch((error: Error) => setNotice(`Rejected: ${error.message}`))
      .finally(() => setBusy(false))
  }

  return (
    <section className="panel governance-section">
      <div className="panel-heading">
        <div>
          <h2>Model intelligence (LLM planner)</h2>
          <p>One place to configure the endpoint the agent uses to interpret engineering intent. The key is stored server-side and never displayed in full.</p>
        </div>
        <Bot size={17} />
      </div>

      {!backendConnected ? (
        <p className="llm-note">Backend not connected. LLM configuration requires the local FastAPI backend.</p>
      ) : (
        <>
          <div className="llm-status">
            <StatusBadge status={status?.configured ? 'REGISTERED' : 'NOT_CONFIGURED'} compact />
            {status && (
              <span className="llm-status-detail">
                Source <strong>{status.source}</strong>
                {status.baseUrl && <> · <code>{status.baseUrl}</code></>}
                {status.model && <> · model <code>{status.model}</code></>}
                {status.apiKeyMasked && <> · key <code>{status.apiKeyMasked}</code></>}
              </span>
            )}
          </div>

          <div className="llm-form">
            <label className="field">
              <span>API base URL</span>
              <input
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                placeholder="https://api.openai.com/v1"
                autoComplete="off"
              />
            </label>
            <label className="field">
              <span>API key</span>
              <input
                type="password"
                value={apiKey}
                onChange={(event) => setApiKey(event.target.value)}
                placeholder={status?.apiKeyMasked || 'sk-…'}
                autoComplete="new-password"
              />
            </label>
            <label className="field">
              <span>Model</span>
              <input
                value={model}
                onChange={(event) => setModel(event.target.value)}
                placeholder="gpt-4o-mini"
                autoComplete="off"
              />
            </label>
          </div>

          <div className="llm-actions">
            <button type="button" className="button primary" disabled={busy} onClick={save}>Save configuration</button>
            <button type="button" className="button secondary" disabled={busy} onClick={clear}>Clear stored key</button>
          </div>

          <p className="llm-note">
            Output is bounded: the LLM only proposes requirement values, which are validated against the typed operation
            registry before planning. Any failure falls back to the deterministic planner. Until configured, the agent
            runs deterministically.
          </p>
          {notice && <p className="llm-notice">{notice}</p>}
        </>
      )}
    </section>
  )
}

export function GovernancePage() {
  const { autonomyMode, setAutonomyMode, tools, audit, activeProject } = useApp()

  return (
    <div className="page">
      <PageHeader
        eyebrow="Organization"
        title="Governance"
        description="Autonomy modes, roles and tool permissions that keep the agent inside engineering guardrails."
      />

      <div className="inline-alert">
        <AlertTriangle size={16} />
        <span>UI preview only. No permission is enforced by this frontend and no audit record is written to a server.</span>
      </div>

      <section className="panel governance-section">
        <div className="panel-heading">
          <div>
            <h2>Autonomy policy</h2>
            <p>Mode is always visible. Changing it is explicit and recorded in the local audit list.</p>
          </div>
          <Lock size={17} />
        </div>
        <div className="mode-grid">
          {modes.map((mode) => (
            <button
              key={mode.id}
              type="button"
              className={`mode-card ${autonomyMode === mode.id ? 'is-active' : ''}`}
              onClick={() => setAutonomyMode(mode.id)}
            >
              <span className="mode-radio" />
              <strong>{mode.title}</strong>
              <p>{mode.description}</p>
              {mode.id === 'ASK_BEFORE_EDITS' && <span className="mode-default">Default</span>}
            </button>
          ))}
        </div>
      </section>

      <LlmSettingsCard />

      <section className="panel governance-section">
        <div className="panel-heading">
          <div>
            <h2>Roles and permission scopes</h2>
            <p>The LLM cannot grant itself permissions. Backend and connector enforce authorization.</p>
          </div>
          <ShieldCheck size={17} />
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr><th>Role</th><th>Read</th><th>Create plan</th><th>Approve</th><th>CAD write</th><th>Restore</th><th>Admin</th></tr>
            </thead>
            <tbody>
              {roles.map((role) => (
                <tr key={role.role}>
                  <td><strong>{role.role}</strong></td>
                  <td>{mark(role.read)}</td><td>{mark(role.plan)}</td><td>{mark(role.approve)}</td>
                  <td>{mark(role.write)}</td><td>{mark(role.restore)}</td><td>{mark(role.admin)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel governance-section">
        <div className="panel-heading">
          <div>
            <h2>Agent and tool inventory</h2>
            <p>Read-only and write tools are separated. Risk tier is assigned by policy, not by the model.</p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th>Tool</th><th>Group</th><th>Version</th><th>Scope</th><th>Risk tier</th><th>Owner</th><th>Status</th></tr></thead>
            <tbody>
              {tools.map((tool) => (
                <tr key={tool.id}>
                  <td><code>{tool.name}</code></td>
                  <td>{tool.group}</td>
                  <td>{tool.version}</td>
                  <td><StatusBadge status={tool.scope} compact /></td>
                  <td>Tier {tool.riskTier}</td>
                  <td>{tool.owner}</td>
                  <td><StatusBadge status={tool.status} compact /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel governance-section">
        <div className="panel-heading">
          <div>
            <h2>Local audit trail</h2>
            <p>Project: {activeProject.name}. Entries are simulated and survive only while the app is open.</p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Detail</th></tr></thead>
            <tbody>
              {audit.map((entry) => (
                <tr key={entry.id}>
                  <td className="mono">{new Date(entry.at).toLocaleTimeString('en-GB')}</td>
                  <td>{entry.actor}</td>
                  <td><span className="audit-action">{entry.action}</span></td>
                  <td>{entry.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
