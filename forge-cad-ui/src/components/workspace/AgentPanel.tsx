import { useEffect, useMemo, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import { useNavigate } from 'react-router-dom'
import {
  AlertTriangle, Bot, Check, FileClock, Lock, Send, ShieldAlert, User,
  X,
} from 'lucide-react'
import { api } from '../../api/client'
import { useApp } from '../../state/AppContext'
import type { ConversationMessage, AutonomyMode } from '../../types'
import { StatusBadge } from '../ui'

const autonomyLabels: Record<AutonomyMode, string> = {
  READ_ONLY: 'Read-only',
  ASK_BEFORE_EDITS: 'Ask before edits',
  AUTO_ALLOWLISTED: 'Auto (allowlisted)',
}



function shortTime(iso: string) {
  const parsed = new Date(iso)
  return Number.isNaN(parsed.getTime()) ? iso.slice(11, 19) : parsed.toLocaleTimeString('en-GB')
}

function SystemCollapse({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false)
  const isHashDump = text.includes('sha256:') && text.length > 140
  if (!isHashDump) return <p>{text}</p>
  return (
    <p className="system-collapse">
      {expanded ? text : `${text.slice(0, 120).trimEnd()}…`}
      <button type="button" className="collapse-toggle" onClick={() => setExpanded((value) => !value)}>
        {expanded ? 'Hide hashes' : 'Show hashes'}
      </button>
    </p>
  )
}

type ChatMessage = { id?: string; runId?: string; role: string; text: string; kind?: string; at: string }

interface Turn {
  user?: ChatMessage
  responses: ChatMessage[]
  runId?: string
}

function buildTurns(messages: ChatMessage[]): Turn[] {
  const turns: Turn[] = []
  for (const message of messages) {
    if (message.role === 'user' || turns.length === 0) {
      if (message.role !== 'user' && turns.length === 0) {
        turns.push({ responses: [message] })
        continue
      }
      turns.push({ user: message.role === 'user' ? message : undefined, responses: [], runId: message.runId })
      if (message.role !== 'user') turns[turns.length - 1].responses.push(message)
      continue
    }
    turns[turns.length - 1].responses.push(message)
  }
  return turns
}

// Merge server-loaded history with the optimistic local feed (agent.messages),
// so a just-sent message is visible instantly instead of being shadowed by a
// stale server copy. Exact-id duplicates drop; optimistic entries (client ids)
// drop once a server message with the same role+text+kind exists.
function mergeMessages(base: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const seen = new Set(base.map((m) => m.id))
  const extras: ChatMessage[] = []
  for (const m of incoming) {
    const duplicate = seen.has(m.id)
      || base.some((b) => b.role === m.role && b.text === m.text && (b.kind ?? '') === (m.kind ?? ''))
    if (!duplicate) { extras.push(m); seen.add(m.id) }
  }
  return [...base, ...extras]
}

function StatusRow({ message, onOpenRunLog }: { message: ChatMessage; onOpenRunLog: () => void }) {
  const [open, setOpen] = useState(false)
  const isExecution = message.kind === 'verification' || message.kind === 'progress'
  const icon = message.kind === 'clarification' ? <ShieldAlert size={13} /> : message.kind === 'verification' ? <Check size={13} /> : <AlertTriangle size={13} />
  return (
    <div className={`status-row is-${message.kind ?? 'note'}`}>
      <span className="status-icon">{icon}</span>
      <div className="status-body">
        <SystemCollapse text={message.text} />
        {isExecution && (
          <button type="button" className="status-loglink" onClick={onOpenRunLog}>
            <FileClock size={11} /> Run log
          </button>
        )}
        {!isExecution && message.text.length > 200 && (
          <button type="button" className="status-loglink" onClick={() => setOpen((value) => !value)}>
            {open ? 'Show less' : 'Show more'}
          </button>
        )}
        {open && <p className="status-extra">{message.text}</p>}
      </div>
      <small>{shortTime(message.at)}</small>
    </div>
  )
}

export function AgentPanel() {
  const {
    agent, selectedNode, selectNode, sendMessage, approvePlan, rejectPlan, revisePlan, autonomyMode, setAutonomyMode,
    backendConnected, backendInfo, activeProject, activeConversationId, setActiveConversationId, refresh,
  } = useApp()
  const fusionLive = backendConnected && backendInfo?.liveFusion === true
  const [draft, setDraft] = useState('')
  const [showPlusMenu, setShowPlusMenu] = useState(false)
  const [uploads, setUploads] = useState<{ name: string; status: 'uploading' | 'done' | 'failed' }[]>([])
  const fileInputRef = useRef<HTMLInputElement>(null)

  const uploadFiles = async (files: FileList | null) => {
    if (!files || !files.length) return
    for (const file of Array.from(files)) {
      setUploads((current) => [...current, { name: file.name, status: 'uploading' }])
      try {
        const form = new FormData()
        form.append('file', file)
        const res = await fetch(`/api/v1/projects/${activeProject.id}/resources`, { method: 'POST', body: form })
        setUploads((current) => current.map((u) => (u.name === file.name ? { ...u, status: res.ok ? 'done' : 'failed' } : u)))
      } catch {
        setUploads((current) => current.map((u) => (u.name === file.name ? { ...u, status: 'failed' } : u)))
      }
    }
  }
  const [revisionNote, setRevisionNote] = useState('')
  const endRef = useRef<HTMLDivElement>(null)
  const firstScroll = useRef(true)
  const [thread, setThread] = useState<ConversationMessage[] | null>(null)

  // Keep the most recent conversation selected so its thread loads on connect.
  useEffect(() => {
    if (!backendConnected) return
    api.chatSessions(activeProject.id).then((items) => {
      if (items.length > 0) setActiveConversationId((current) => current ?? items[0].id)
    }).catch(() => undefined)
  }, [activeProject.id, backendConnected, agent.runId])

  useEffect(() => {
    if (!backendConnected) { setThread(null); return }
    api.conversation(activeProject.id).then(setThread).catch(() => setThread(null))
  }, [activeProject.id, backendConnected, agent.runId])
  const demoMode = !backendConnected
  // Session feed, tagged with the conversation id it belongs to: a stale load
  // for a PREVIOUS conversation must never render (the "new chat shows old
  // messages" bug). Refetches on run progress so in-run updates appear.
  const [sessionThread, setSessionThread] = useState<{ id: string; messages: ConversationMessage[]; plan: import('../../types').DesignPlan | null; runState: string } | null>(null)
  // Just-sent messages shown optimistically until the loaded feed contains them.
  const [pending, setPending] = useState<ChatMessage[]>([])

  useEffect(() => {
    if (!activeConversationId || !backendConnected) { setSessionThread(null); return }
    let cancelled = false
    api.sessionMessages(activeConversationId)
      .then((payload) => {
        if (cancelled) return
        setSessionThread({
          id: activeConversationId,
          messages: payload.messages,
          plan: payload.plan
            ? {
                ...payload.plan,
                requirements: payload.plan.requirements ?? [],
                operations: payload.plan.operations ?? [],
                protectedRefs: payload.plan.protectedRefs ?? [],
                assumptions: payload.plan.assumptions ?? [],
                verificationSteps: payload.plan.verificationSteps ?? [],
              }
            : null,
          runState: 'LOADED',
        })
      })
      .catch(() => { if (!cancelled) setSessionThread(null) })
    return () => { cancelled = true }
  }, [activeConversationId, backendConnected, agent.messages.length, agent.runState])

  // Optimistic copies are dropped once the loaded conversation contains them,
  // and discarded entirely on a conversation switch (they belong to that thread).
  useEffect(() => { setPending([]) }, [activeConversationId])

  useEffect(() => {
    setPending((current) => {
      if (!current.length || sessionThread?.id !== activeConversationId) return current
      const loaded = sessionThread.messages as ChatMessage[]
      const remaining = current.filter((p) => !loaded.some((m) => m.role === 'user' && m.text === p.text))
      return remaining.length === current.length ? current : remaining
    })
  }, [sessionThread, activeConversationId])

  // When a conversation is active, show ONLY that conversation's loaded feed
  // plus optimistic pending messages — never another conversation's content.
  // Without an active conversation (offline/demo), fall back to the live feed.
  const mergedLiveMessages = useMemo(
    () => mergeMessages((thread ?? []) as ChatMessage[], agent.messages as ChatMessage[]),
    [thread, agent.messages],
  )

  const sessionLoaded = !!activeConversationId && sessionThread?.id === activeConversationId
  const view = activeConversationId
    ? {
        messages: [
          ...(sessionLoaded ? (sessionThread!.messages as ChatMessage[]) : []),
          ...pending,
        ],
        plan: sessionLoaded ? sessionThread!.plan : null,
        runState: sessionLoaded ? sessionThread!.runState : agent.runState,
        historical: false,
      }
    : { messages: mergedLiveMessages, plan: agent.plan, runState: agent.runState, historical: false }

  const submit = (text: string) => {
    const trimmed = text.trim()
    if (!trimmed) return
    const withRef = selectedNode && /here|this|selected/i.test(trimmed)
      ? `${trimmed} [entity_ref: ${selectedNode.occurrencePath?.join('/') ?? selectedNode.id}]`
      : trimmed
    if (selectedNode) selectNode(null)
    setPending((current) => [
      ...current,
      { id: `local_${Date.now()}`, role: 'user', text: withRef, at: new Date().toLocaleTimeString('en-GB') },
    ])
    sendMessage(withRef, activeConversationId)
    setDraft('')
    if (composerRef.current) composerRef.current.style.height = 'auto'
    setTimeout(() => { const el = scrollRef.current; if (el) el.scrollTop = el.scrollHeight }, 120)
  }

  const isBusy = ['EXECUTING', 'VERIFYING', 'PLANNING', 'INSPECTING_CONTEXT', 'RETRIEVING_EVIDENCE', 'UNDERSTANDING'].includes(agent.runState)
  const isThinking = ['UNDERSTANDING', 'INSPECTING_CONTEXT', 'RETRIEVING_EVIDENCE', 'PLANNING'].includes(agent.runState)

  // Self-healing: SSE can silently die in long-lived tabs, which would leave
  // the typing indicator stuck forever. While the agent is thinking, poll the
  // state every 3s as a safety net — the poll stops as soon as the run leaves
  // a thinking state (completed, clarification, awaiting approval, failed).
  useEffect(() => {
    if (!isThinking || !backendConnected) return
    const id = window.setInterval(() => { void refresh().catch(() => undefined) }, 3000)
    return () => window.clearInterval(id)
  }, [isThinking, backendConnected, refresh])
  const navigate = useNavigate()
  const openRunLog = () => navigate('/runlog')
  const composingRef = useRef(false)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  const turns = useMemo(() => buildTurns(view.messages as ChatMessage[]), [view.messages])

  const scrollRaf = useRef<number | null>(null)
  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 140
    if (firstScroll.current || nearBottom) {
      if (scrollRaf.current !== null) cancelAnimationFrame(scrollRaf.current)
      // Container-scoped, instant: never scrolls the page, never fights
      // smooth animations while receipts stream in.
      scrollRaf.current = requestAnimationFrame(() => {
        el.scrollTop = el.scrollHeight
        firstScroll.current = false
      })
    }
  }, [agent.messages.length, agent.runState, thread?.length, view.plan?.approvalState, view.messages.length, isThinking])
  useEffect(() => () => { if (scrollRaf.current !== null) cancelAnimationFrame(scrollRaf.current) }, [])

  return (
    <aside className="agent-panel" aria-label="Conversational CAD agent">

      {demoMode && (
        <div className="active-context">
          <div className="context-row">
            <span>Active document</span>
            <strong>{agent.activeDocument}</strong>
          </div>
          <div className="context-grid">
            <span>Revision <strong>{agent.revision}</strong></span>
            <span>Design type <strong>{agent.designType}</strong></span>
            <span>Units <strong>{agent.units}</strong></span>
          </div>
          <div className="context-selection">
            {selectedNode ? (
              <>
                <Check size={13} />
                <span>Selection passed explicitly:</span>
                <code>{selectedNode.occurrencePath?.join(' / ') ?? selectedNode.id}</code>
              </>
            ) : (
              <>
                <ShieldAlert size={13} />
                <span>No selection. Ambiguous targets must be resolved before a write.</span>
              </>
            )}
          </div>
        </div>
      )}

      <div className="conversation-scroll" ref={scrollRef}>
        <div className="conversation-inner">
        {turns.map((turn, turnIndex) => (
          <div key={turn.user?.id ?? `turn-${turnIndex}`} className="turn">
            {turn.user && (
              <div className="message message-user">
                <p>{turn.user.text}</p>
                <span className="msg-avatar msg-avatar-human" aria-label="You"><User size={13} /></span>
              </div>
            )}
            <div className="turn-responses">
              {turn.responses.map((message, index) => {
                const key = message.id ?? `${turnIndex}-${index}`
                if (message.kind === 'clarification') {
                  return (
                    <div key={key} className="agent-row">
                      <span className="msg-avatar msg-avatar-agent" aria-label="Agent"><Bot size={13} /></span>
                      <div className="clarify-card">
                        <p>{message.text}</p>
                      </div>
                    </div>
                  )
                }
                if (message.kind === 'progress' || message.kind === 'verification' || message.role === 'system') {
                  return <StatusRow key={key} message={message} onOpenRunLog={openRunLog} />
                }
                return (
                  <div key={key} className="message message-agent">
                    <span className="msg-avatar msg-avatar-agent" aria-label="Agent"><Bot size={13} /></span>
                    <div className="message-md">
                      <Markdown>{message.text}</Markdown>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        ))}

        {isThinking && (
          <div className="agent-row">
            <span className="msg-avatar msg-avatar-agent" aria-label="Agent"><Bot size={13} /></span>
            <div className="typing-indicator" role="status" aria-label="Agent is thinking">
              <span /><span /><span />
            </div>
          </div>
        )}

        {view.messages.length === 0 && !isBusy && !isThinking && (
          <div className="chat-empty">
            <p><strong>New conversation</strong></p>
            <p>Describe a design or modification to start this thread. Everything you build stays in the shared Engineering Context.</p>
          </div>
        )}

        {view.plan && (
          <details
            className={`plan-card ${view.plan.approvalState.toLowerCase()} ${view.plan.approvalState === 'PENDING' ? '' : 'is-resolved'}`}
            open={view.plan.approvalState === 'PENDING'}
          >
            <summary className="plan-summary">
              <div className="plan-header">
                <div>
                  <span className="plan-kicker">
                    {view.plan.approvalState === 'APPROVED' ? 'Plan · executed' : 'Review before approval'} · {view.plan.id}
                  </span>
                  <h3>{view.plan.goal}</h3>
                </div>
                <StatusBadge status={view.plan.approvalState} compact />
              </div>
            </summary>

            <details className="plan-hashes-details">
              <summary>Hashes · revision {view.plan.expectedRevision}</summary>
              <div className="plan-hashes">
                <div><span>Plan hash</span><code>{view.plan.planHash}</code></div>
                <div><span>Batch hash</span><code>{view.plan.batchHash}</code></div>
                <div><span>Expires</span><code>{view.plan.expiresAt}</code></div>
              </div>
            </details>

            {view.plan.approvalState === 'PENDING' && (
              <div className="plan-actions">
                <label className="field tiny">
                  <span>Revision note (optional)</span>
                  <input value={revisionNote} onChange={(event) => setRevisionNote(event.target.value)} placeholder="Describe what should change" />
                </label>
                <div className="plan-buttons">
                  <button
                    type="button"
                    className="button primary"
                    disabled={isBusy}
                    onClick={approvePlan}
                    title={autonomyMode === 'READ_ONLY' ? 'Read-only mode blocks writes' : 'Record server-side approval'}
                  >
                    <Check size={14} /> Approve plan
                  </button>
                  <button type="button" className="button secondary" onClick={rejectPlan}><X size={14} /> Reject</button>
                  <button type="button" className="button ghost" onClick={() => revisePlan(revisionNote)}>Revise</button>
                </div>
                <p className="plan-footnote">
                  Approval binds to the exact hashes above and is recorded by the backend. Commands dispatch through the live Fusion session when connected.
                </p>
              </div>
            )}

            {view.plan.approvalState !== 'PENDING' && (
              <div className="plan-resolved plan-resolved-compact">
                <span>{agent.lastAudit}</span>
              </div>
            )}

            <details className="plan-details">
              <summary>Plan details · understanding, requirements, operations, checks</summary>

              <div className="plan-section">
                <h4>Current understanding</h4>
                <p>{view.plan.understanding}</p>
              </div>

              <div className="plan-section">
                <h4>Target</h4>
                <p>{view.plan.target}</p>
              </div>

              <div className="plan-section">
                <h4>Requirements</h4>
                <ul className="compact-list">
                  {(view.plan.requirements ?? []).map((requirement: any) => (
                    <li key={requirement.id ?? requirement.type}>
                      {requirement.type} = {requirement.value}{requirement.unit ? ` ${requirement.unit}` : ''}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="plan-section">
                <h4>Proposed operations</h4>
                <div className="plan-operations">
                  {(view.plan.operations ?? []).map((operation: any) => (
                    <div key={operation.id} className="plan-operation">
                      <span className="mono">{operation.id}</span>
                      <div>
                        <strong>{operation.operation} <small>v{operation.version}</small></strong>
                        <span>{operation.target} · {operation.parameters}</span>
                      </div>
                      <span className="risk-chip">T{operation.riskTier}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="plan-section">
                <h4>Protected references</h4>
                <div className="chip-row">
                  {(view.plan.protectedRefs ?? []).map((ref: any) => <span key={ref} className="chip">{ref}</span>)}
                </div>
              </div>

              <div className="plan-section">
                <h4>Assumptions</h4>
                <ul className="compact-list warning-list">
                  {(view.plan.assumptions ?? []).map((assumption: string) => <li key={assumption}>{assumption}</li>)}
                </ul>
              </div>

              <div className="plan-section">
                <h4>Verification steps</h4>
                <ul className="compact-list">
                  {(view.plan.verificationSteps ?? []).map((step: string) => <li key={step}>{step}</li>)}
                </ul>
              </div>
            </details>
          </details>
        )}

        {(agent.runState === 'EXECUTING' || agent.runState === 'VERIFYING') && (
          <div className="progress-card">
            <div className="progress-header">
              <span>{view.runState === 'VERIFYING' ? 'Verification' : 'Execution progress'}</span>
              <strong>{agent.executionProgress}%</strong>
            </div>
            <div className="progress-track"><div style={{ width: `${agent.executionProgress}%` }} /></div>
            <p><AlertTriangle size={13} /> {fusionLive ? 'Executing in your live Fusion session…' : 'Simulated execution — no live Fusion receipt exists.'}</p>
          </div>
        )}

        <div ref={endRef} />
        </div>
      </div>

      <div className="composer">
        <div className="composer-input">
          <button
            type="button"
            className={`composer-plus ${showPlusMenu ? 'is-open' : ''}`}
            onClick={() => setShowPlusMenu((value) => !value)}
            aria-label="Attach files or change agent mode"
            aria-expanded={showPlusMenu}
            title="Attach files · agent mode"
          >
            +
          </button>
          {showPlusMenu && (
            <>
              <button type="button" className="dropdown-backdrop" aria-label="Close menu" onClick={() => setShowPlusMenu(false)} />
              <div className="plus-menu" role="menu" aria-label="Attach files or change agent mode">
                <button
                  type="button"
                  className="plus-menu-item"
                  role="menuitem"
                  onClick={() => { setShowPlusMenu(false); fileInputRef.current?.click() }}
                >
                  <FileClock size={14} /> Attach PDF, image or document
                </button>
                <div className="plus-menu-divider" />
                <div className="plus-menu-label">Agent mode</div>
                {(Object.keys(autonomyLabels) as AutonomyMode[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={`plus-menu-item ${autonomyMode === mode ? 'is-active' : ''}`}
                    role="menuitemradio"
                    aria-checked={autonomyMode === mode}
                    onClick={() => { setAutonomyMode(mode); setShowPlusMenu(false) }}
                  >
                    <Lock size={13} /> {autonomyLabels[mode]}
                    {autonomyMode === mode && <Check size={13} className="plus-check" />}
                  </button>
                ))}
              </div>
            </>
          )}
          <div className="composer-middle">
            {selectedNode && (
              <span className="target-chip">
                <Check size={11} />
                <span>{selectedNode.occurrencePath?.join(' / ') ?? selectedNode.id}</span>
                <button type="button" onClick={() => selectNode(null)} aria-label="Remove target">×</button>
              </span>
            )}
            <textarea
              ref={composerRef}
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value)
                const el = event.target
                el.style.height = 'auto'
                el.style.height = `${Math.min(el.scrollHeight, 160)}px`
              }}
              onCompositionStart={() => { composingRef.current = true }}
              onCompositionEnd={() => { composingRef.current = false }}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !(event.nativeEvent.isComposing || composingRef.current)) {
                  event.preventDefault()
                  if (draft.trim()) submit(draft)
                }
              }}
              placeholder="Describe a design or modification…"
              rows={2}
              aria-label="Message the CAD agent"
            />
          </div>
          <button type="button" className="send-button" onClick={() => submit(draft)} aria-label="Send message" disabled={!draft.trim()}>
            <Send size={16} />
          </button>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.md,.csv,.json,.step,.stp,.xlsx,.docx"
          style={{ display: 'none' }}
          onChange={(event) => { void uploadFiles(event.target.files); event.target.value = '' }}
        />
        {uploads.length > 0 && (
          <div className="upload-chips">
            {uploads.slice(-4).map((upload, index) => (
              <span key={`${upload.name}-${index}`} className={`upload-chip is-${upload.status}`}>
                {upload.status === 'done' ? '✓' : upload.status === 'uploading' ? '…' : '✕'} {upload.name}
              </span>
            ))}
          </div>
        )}
      </div>
    </aside>
  )
}
