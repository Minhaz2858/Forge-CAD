import { useEffect, useRef, useState } from 'react'
import type { CSSProperties, PointerEvent as ReactPointerEvent } from 'react'
import { MessageSquare, X } from 'lucide-react'
import { useNavigate, useParams } from 'react-router-dom'
import { useApp } from '../state/AppContext'
import { EngineeringContext } from '../components/workspace/EngineeringContext'
import { DemoViewport } from '../components/workspace/DemoViewport'
import { ContextualPanel } from '../components/workspace/ContextualPanel'
import { AgentPanel } from '../components/workspace/AgentPanel'

const NARROW_QUERY = '(max-width: 1180px)'

export function WorkspacePage() {
  const { uiEpoch, backendConnected, backendInfo, refresh, showOutline, setShowOutline,
    activeProject, activeProjectId, setActiveProject, activeConversationId, setActiveConversationId } = useApp()
  const { projectId: urlProjectId, conversationId: urlConversationId } = useParams()
  const navigate = useNavigate()

  // Deep link: /workspace/:projectId loads that project's workspace.
  useEffect(() => {
    if (urlProjectId && urlProjectId !== activeProjectId) setActiveProject(urlProjectId)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlProjectId, activeProjectId])

  // Single conversation ↔ URL sync, guarded by a ref so the two directions
  // (deep link → state, state → address bar) can never ping-pong each other.
  const syncedConvRef = useRef<string | null>(null)
  useEffect(() => {
    if (urlConversationId && urlConversationId !== syncedConvRef.current) {
      // URL is authoritative for deep links: load that conversation.
      syncedConvRef.current = urlConversationId
      if (urlConversationId !== activeConversationId) setActiveConversationId(urlConversationId)
      return
    }
    if (!activeConversationId && urlConversationId) {
      // Conversation was deleted/cleared: drop it from the address bar.
      syncedConvRef.current = null
      navigate(`/workspace/${activeProject.id}`, { replace: true })
      return
    }
    if (activeConversationId && activeConversationId !== syncedConvRef.current) {
      // State changed without a URL change (e.g. auto-select): update address bar.
      syncedConvRef.current = activeConversationId
      const target = `/workspace/${activeProject.id}/${activeConversationId}`
      if (window.location.pathname !== target) navigate(target, { replace: true })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlConversationId, activeConversationId, activeProject.id])

  const fusionLive = backendConnected && backendInfo?.liveFusion === true
  const [agentOpen, setAgentOpen] = useState(false)
  // Once the user manually toggles the conversation, auto-behaviour stands down.
  const userToggledAgent = useRef(false)

  // Narrow viewport (minimized window): in demo mode the conversation is a drawer —
  // open it automatically so it is never hidden behind the button. In live mode the
  // chat is the primary in-flow surface, so the drawer stays closed.
  useEffect(() => {
    const query = window.matchMedia(NARROW_QUERY)
    const apply = () => {
      if (query.matches && !userToggledAgent.current) setAgentOpen(!fusionLive)
    }
    apply()
    query.addEventListener('change', apply)
    return () => query.removeEventListener('change', apply)
  }, [fusionLive])

  // Narrow viewport: the model outline starts closed so the chat leads; the user
  // can reopen it with the topbar outline toggle.
  useEffect(() => {
    const query = window.matchMedia(NARROW_QUERY)
    const apply = () => {
      if (query.matches) setShowOutline(false)
    }
    apply()
    query.addEventListener('change', apply)
    return () => query.removeEventListener('change', apply)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Reload the conversation history when the workspace opens: the latest run
  // may have completed since the last state fetch.
  useEffect(() => {
    if (backendConnected) void refresh().catch(() => undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Draggable Engineering Context width (drag its left edge; double-click resets).
  const [ecWidth, setEcWidth] = useState(() => {
    const stored = Number(window.localStorage.getItem('ecPanelWidth'))
    return Number.isFinite(stored) && stored >= 280 && stored <= 640 ? stored : 340
  })
  const [resizingEc, setResizingEc] = useState(false)
  const ecSlotRef = useRef<HTMLDivElement>(null)

  const startEcResize = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault()
    const slot = ecSlotRef.current
    if (!slot) return
    const startX = event.clientX
    const startWidth = slot.getBoundingClientRect().width
    setResizingEc(true)
    let last = startWidth
    const onMove = (moveEvent: PointerEvent) => {
      last = Math.min(640, Math.max(280, Math.round(startWidth - (moveEvent.clientX - startX))))
      setEcWidth(last)
    }
    const onUp = () => {
      setResizingEc(false)
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      try { window.localStorage.setItem('ecPanelWidth', String(last)) } catch { /* private mode */ }
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  return (
    <div className="page workspace-page">
      <div className="workspace-actions">
        {!fusionLive && (
          <button
            type="button"
            className="button primary agent-toggle"
            onClick={() => { userToggledAgent.current = true; setAgentOpen(true) }}
          >
            <MessageSquare size={15} /> Agent
          </button>
        )}
      </div>

      <div
        className={`workspace-grid ${fusionLive ? 'is-live-two-col' : ''} ${fusionLive && !showOutline ? 'outline-hidden' : ''} ${resizingEc ? 'is-resizing' : ''}`}
        key={uiEpoch}
        style={{ '--ec-width': `${ecWidth}px` } as CSSProperties}
      >
        {fusionLive && (
          <div className="outline-slot" aria-hidden={!showOutline} ref={ecSlotRef}>
            <div className="outline-float">
              <EngineeringContext onCollapse={() => setShowOutline(false)} />
            </div>
            <div
              className="ec-resizer"
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize Engineering Context panel"
              title="Drag to resize · double-click to reset"
              onPointerDown={startEcResize}
              onDoubleClick={() => { setEcWidth(340); try { window.localStorage.removeItem('ecPanelWidth') } catch { /* ignore */ } }}
            />
          </div>
        )}
        {!fusionLive && (
          <div className="workspace-center">
            <DemoViewport />
            <ContextualPanel />
          </div>
        )}
        <div className={`agent-column ${agentOpen ? 'is-open' : ''}`}>
          <button
            type="button"
            className="agent-close"
            aria-label="Close agent"
            onClick={() => { userToggledAgent.current = true; setAgentOpen(false) }}
          >
            <X size={18} />
          </button>
          <AgentPanel />
        </div>
      </div>

      {agentOpen && !fusionLive && (
        <button type="button" className="mobile-scrim agent-scrim" aria-label="Close agent" onClick={() => setAgentOpen(false)} />
      )}
    </div>
  )
}
