import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  Activity,
  WifiOff,
  AlertTriangle,
  Moon,
  Plus,
  HelpCircle,
  Sun,
  Box,
  Check,
  ChevronDown,
  Cpu,
  EllipsisVertical,
  Files,
  GitCompare,
  History,
  LayoutDashboard,
  Lock,
  Menu,
  Pencil,
  Pin,
  ScrollText,
  Server,
  Settings2,
  ShieldCheck,
  Trash2,
  Users,

  X,
} from 'lucide-react'
import { useApp } from '../state/AppContext'
import { api } from '../api/client'
import type { FusionSessionState } from '../types'

const navigation = [
  { to: '/projects', label: 'Projects', icon: LayoutDashboard },
  { to: '/resources', label: 'Project resources', icon: Files },
  { to: '/workspace', label: 'CAD workspace', icon: Box },
  { to: '/options', label: 'Design options', icon: GitCompare },
  { to: '/history', label: 'Version history', icon: History },
]

// Pages tucked into the user (avatar) menu
const profileNav = [
  { to: '/verification', label: 'Verification', icon: ShieldCheck },
  { to: '/runlog', label: 'Run log', icon: ScrollText },
  { to: '/governance', label: 'Settings', icon: Settings2 },
]

function humanState(state: FusionSessionState) {
  return state.replaceAll('_', ' ').toLowerCase().replace(/^./, (c) => c.toUpperCase())
}

function ProjectSwitcher() {
  const {  projects, activeProject, setActiveProject } = useApp()
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()

  return (
    <div className="project-switcher">
      <button
        type="button"
        className="project-switcher-button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-label="Switch project"
      >
        <span className="project-switcher-dot" />
        <span className="project-switcher-name">{activeProject.name}</span>
        <ChevronDown size={14} />
      </button>
      {open && (
        <>
          <button type="button" className="dropdown-backdrop" aria-label="Close project menu" onClick={() => setOpen(false)} />
          <div className="project-dropdown" role="menu">
            <div className="dropdown-heading">Switch project</div>
            {projects.map((project) => (
              <button
                key={project.id}
                type="button"
                role="menuitem"
                className={`project-option ${project.id === activeProject.id ? 'is-current' : ''}`}
                onClick={() => {
                  setActiveProject(project.id)
                  setOpen(false)
                  if (window.location.pathname === '/workspace') navigate('/workspace', { replace: true })
                }}
              >
                <span className="project-option-main">
                  <strong>{project.name}</strong>
                  <small>{project.domain}</small>
                </span>
                <span className="project-option-state">
                  {project.id === activeProject.id && <Check size={14} />}
                  {project.status === 'ARCHIVED' && <Lock size={13} />}
                </span>
              </button>
            ))}
            <div className="dropdown-note">Project context is isolated. Switching clears transient selections.</div>
          </div>
        </>
      )}
    </div>
  )
}

function ConnectionDrawer() {
  const { connectionOpen, setConnectionOpen, activeProject, projects, backendConnected, backendInfo } = useApp()
  if (!connectionOpen) return null
  const fusionLive = backendConnected && backendInfo?.liveFusion === true

  return (
    <div className="drawer-layer">
      <button type="button" className="drawer-scrim" aria-label="Close connection panel" onClick={() => setConnectionOpen(false)} />
      <aside className="connection-drawer" aria-label="Connection and device status">
        <div className="drawer-header">
          <div>
            <h2>Connections &amp; devices</h2>
            <p>Backend and Fusion session status are shown separately.</p>
          </div>
          <button type="button" className="icon-button" aria-label="Close" onClick={() => setConnectionOpen(false)}>
            <X size={18} />
          </button>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-title"><Server size={15} /> Forge backend</div>
          <div className="connection-row">
            <span className={`status-dot ${backendConnected ? 'good' : 'warning'}`} />
            <div>
              <strong>{backendConnected ? 'Forge local API' : 'Mock API'}</strong>
              <small>
                {backendConnected
                  ? `Adapter: ${backendInfo?.fusionAdapter ?? 'unavailable'} · REST state verified`
                  : 'No backend request has been made by this UI build.'}
              </small>
            </div>
          </div>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-title"><Cpu size={15} /> Fusion Desktop session</div>
          <div className="connection-row">
            <span className={`status-dot ${fusionLive ? 'good' : 'warning'}`} />
            <div>
              <strong>{fusionLive ? 'Connected — FusionMCP bridge' : 'Not connected'}</strong>
              <small>
                {fusionLive
                  ? `Fusion ${backendInfo?.fusionVersion ?? ''} · document “${backendInfo?.fusionDocument ?? 'unknown'}”. Approved plans create real geometry.`
                  : `Run the FusionMCP add-in inside Fusion 360 to stream live commands. Active project: ${activeProject.name}.`}
              </small>
            </div>
          </div>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-title"><Users size={15} /> Dispatch paths</div>
          <div className="empty-inline">
            <AlertTriangle size={16} />
            {fusionLive
              ? 'Typed commands execute on Fusion’s main thread through the FusionMCP bridge at 127.0.0.1:9876.'
              : 'Reference loopback connector on 127.0.0.1:8787 records simulated receipts until a Fusion session is connected.'}
          </div>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-title"><Activity size={15} /> Project connection states</div>
          {projects.map((project) => (
            <div key={project.id} className="mini-connection-row">
              <span>{project.name}</span>
              <span className={`mini-state ${fusionLive || project.fusionState === 'CONNECTED' ? 'good' : 'idle'}`}>
                {fusionLive ? 'Connected' : humanState(project.fusionState)}
              </span>
            </div>
          ))}
        </div>

        <div className="drawer-footnote">
          <WifiOff size={14} /> {backendConnected
            ? 'Run transitions stream over SSE; the workspace refreshes from REST endpoints.'
            : 'Connect the backend for live run events.'}
        </div>
      </aside>
    </div>
  )
}

export function AppShell() {
  const {
    sidebarOpen, setSidebarOpen, setConnectionOpen,
    stateResolved, theme, toggleTheme, showOutline, setShowOutline,
    backendConnected, activeProject, activeConversationId, setActiveConversationId,
    agent,
  } = useApp()
  const navigate = useNavigate()
  const [conversations, setConversations] = useState<{ id: string; title: string; pinned: boolean }[]>([])
  const [workspaceOpen, setWorkspaceOpen] = useState(true)
  const [profileOpen, setProfileOpen] = useState(false)
  const [menuId, setMenuId] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [renamingId, setRenamingId] = useState<string | null>(null)
  const [renameDraft, setRenameDraft] = useState('')
  const composingRef = useRef(false)
  // Narrow viewport: the sidebar is an off-canvas drawer with a scrim.
  const [isNarrow, setIsNarrow] = useState(() => window.matchMedia('(max-width: 900px)').matches)

  useEffect(() => {
    const query = window.matchMedia('(max-width: 900px)')
    const apply = () => setIsNarrow(query.matches)
    apply()
    query.addEventListener('change', apply)
    return () => query.removeEventListener('change', apply)
  }, [])

  // Desktop: the sidebar starts expanded so the topbar toggle collapses it.
  useEffect(() => {
    if (window.matchMedia('(min-width: 901px)').matches) setSidebarOpen(true)
  }, [])

  useEffect(() => {
    if (!backendConnected) { setConversations([]); return }
    api.chatSessions(activeProject.id)
      .then((sessions) => setConversations(sessions.slice(0, 8).map((s) => ({
        id: s.id,
        title: s.title,
        pinned: s.pinned === true,
      }))))
      .catch(() => setConversations([]))
    // agent.runId: re-fetch when a run starts/completes so auto-titled
    // conversations ("first message" naming) appear without a reload.
  }, [activeProject.id, backendConnected, activeConversationId, agent.runId])

  const refreshConversations = () => {
    if (!backendConnected) return
    api.chatSessions(activeProject.id)
      .then((sessions) => setConversations(sessions.slice(0, 8).map((s) => ({
        id: s.id, title: s.title, pinned: s.pinned === true,
      }))))
      .catch(() => undefined)
  }

  const handleRenameSave = (conv: { id: string; title: string }) => {
    if (renamingId !== conv.id) return
    const next = renameDraft.trim()
    setRenamingId(null)
    if (!next || next === conv.title) return
    api.renameChatSession(conv.id, next)
      .then((updated) => setConversations((prev) => prev.map((c) => (c.id === conv.id ? { ...c, title: updated.title } : c))))
      .catch(() => refreshConversations())
  }

  const handleTogglePin = (conv: { id: string; pinned: boolean }) => {
    api.pinChatSession(conv.id, !conv.pinned)
      .then((updated) => {
        setConversations((prev) => {
          const next = prev.map((c) => (c.id === conv.id ? { ...c, pinned: updated.pinned === true } : c))
          next.sort((a, b) => Number(b.pinned) - Number(a.pinned))
          return next
        })
      })
      .catch(() => refreshConversations())
  }

  const handleDelete = (conv: { id: string }) => {
    api.deleteChatSession(conv.id)
      .then(() => {
        setConversations((prev) => prev.filter((c) => c.id !== conv.id))
        if (activeConversationId === conv.id) setActiveConversationId(null)
        setMenuId(null)
        setConfirmDeleteId(null)
      })
      .catch(() => undefined)
  }

  if (!stateResolved) {
    return (
      <div className="app-loading" role="status" aria-live="polite">
        <p>Connecting to the Forge CAD backend…</p>
        <small>If no backend is running, the app opens in clearly labeled offline demo mode.</small>
      </div>
    )
  }


  return (
    <div className={`app-shell ${!sidebarOpen ? 'sidebar-collapsed' : ''}`}>
      <header className="topbar">
        <button
          type="button"
          className="icon-button nav-toggle"
          aria-label="Toggle navigation"
          aria-expanded={sidebarOpen}
          onClick={() => setSidebarOpen(!sidebarOpen)}
        >
          <Menu size={19} />
        </button>

        <div className="brand">
          <div className="brand-mark" aria-hidden="true">F</div>
          <div className="brand-copy">
            <strong>Forge CAD</strong>
            <span>Conversational CAD for engineering teams</span>
          </div>
        </div>

        <div className="topbar-spacer" />
        <ProjectSwitcher />

        <button type="button" className="theme-toggle" onClick={() => setShowOutline(!showOutline)} aria-label="Toggle model outline" title="Model outline">
          <LayoutDashboard size={15} />
        </button>

      </header>



      <div className="shell-body">
        <aside className={`sidebar ${sidebarOpen ? 'is-open' : ''}`}>
          {/* Top: New chat */}
          <div className="sidebar-head">
            <button
              type="button"
              className="new-chat-button"
              onClick={() => {
                api.createChatSession(activeProject.id, 'New conversation')
                  .then((session) => {
                    setActiveConversationId(session.id)
                    navigate(`/workspace/${activeProject.id}/${session.id}`)
                    setSidebarOpen(false)
                  })
                  .catch(() => undefined)
              }}
            >
              <Plus size={17} strokeWidth={2.2} />
              <span>New chat</span>
            </button>
          </div>

          {/* Middle: workspace nav + recent chats (scrollable) */}
          <div className="sidebar-scroll">
            <div className="workspace-section">
              <button
                type="button"
                className="section-toggle"
                onClick={() => setWorkspaceOpen((v) => !v)}
                aria-expanded={workspaceOpen}
              >
                <ChevronDown size={13} className={`section-chevron ${workspaceOpen ? '' : 'is-collapsed'}`} />
                <span>Workspace</span>
              </button>
              {workspaceOpen && (
                <nav className="sidebar-nav">
                  {navigation.map(({ to, label, icon: Icon }) => (
                    <NavLink
                      key={to}
                      to={to}
                      className={({ isActive }) => `sidebar-link ${isActive ? 'is-active' : ''}`}
                      onClick={() => setSidebarOpen(false)}
                    >
                      <Icon size={16} />
                      <span>{label}</span>
                    </NavLink>
                  ))}
                </nav>
              )}
            </div>

            <div className="recents-section">
              <div className="recents-label">Recent chat</div>
              {conversations.length === 0 && <p className="conversations-empty">No conversations yet.</p>}
              {conversations.map((conv) => (
                <div
                  key={conv.id}
                  className={`conversation-item ${activeConversationId === conv.id ? 'is-active' : ''} ${conv.pinned ? 'is-pinned' : ''}`}
                >
                  {renamingId === conv.id ? (
                    <input
                      className="conversation-rename"
                      value={renameDraft}
                      autoFocus
                      onChange={(e) => setRenameDraft(e.target.value)}
                      onCompositionStart={() => { composingRef.current = true }}
                      onCompositionEnd={() => { composingRef.current = false }}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && !composingRef.current) { e.preventDefault(); handleRenameSave(conv) }
                        if (e.key === 'Escape') setRenamingId(null)
                      }}
                      onBlur={() => handleRenameSave(conv)}
                    />
                  ) : (
                    <>
                      <button
                        type="button"
                        className="conversation-open"
                        onClick={() => {
                          setActiveConversationId(conv.id)
                          navigate(`/workspace/${activeProject.id}/${conv.id}`)
                          setSidebarOpen(false)
                        }}
                        title={conv.title}
                      >
                        {conv.pinned && <Pin size={12} className="pin-flag" />}
                        <span className="conversation-title">
                          {conv.title.length > 34 ? `${conv.title.slice(0, 34)}…` : conv.title}
                        </span>
                      </button>
                      <button
                        type="button"
                        className="conversation-menu-button"
                        aria-label="Conversation options"
                        onClick={(e) => { e.stopPropagation(); setConfirmDeleteId(null); setMenuId(menuId === conv.id ? null : conv.id) }}
                      >
                        <EllipsisVertical size={15} />
                      </button>
                      {menuId === conv.id && (
                        <>
                          <button type="button" className="dropdown-backdrop" aria-label="Close conversation menu" onClick={() => setMenuId(null)} />
                          <div className="conversation-menu" role="menu">
                            {confirmDeleteId === conv.id ? (
                              <>
                                <div className="conversation-menu-confirm">Delete this conversation?</div>
                                <button type="button" role="menuitem" className="conversation-menu-row is-danger" onClick={() => handleDelete(conv)}>
                                  <Trash2 size={13} /><span>Delete</span>
                                </button>
                                <button type="button" role="menuitem" className="conversation-menu-row" onClick={() => { setConfirmDeleteId(null); setMenuId(null) }}>
                                  <span>Cancel</span>
                                </button>
                              </>
                            ) : (
                              <>
                                <button type="button" role="menuitem" className="conversation-menu-row" onClick={() => { setMenuId(null); setRenameDraft(conv.title); setRenamingId(conv.id) }}>
                                  <Pencil size={13} /><span>Rename</span>
                                </button>
                                <button type="button" role="menuitem" className="conversation-menu-row" onClick={() => { setMenuId(null); handleTogglePin(conv) }}>
                                  <Pin size={13} /><span>{conv.pinned ? 'Unpin' : 'Pin'}</span>
                                </button>
                                <button type="button" role="menuitem" className="conversation-menu-row is-danger" onClick={() => setConfirmDeleteId(conv.id)}>
                                  <Trash2 size={13} /><span>Delete</span>
                                </button>
                              </>
                            )}
                          </div>
                        </>
                      )}
                    </>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Bottom: Other — user avatar opens the profile menu */}
          <div className="sidebar-other">
            {profileOpen && (
              <>
                <button type="button" className="dropdown-backdrop" aria-label="Close profile menu" onClick={() => setProfileOpen(false)} />
                <div className="profile-menu" role="menu">
                  {profileNav.map(({ to, label, icon: Icon }) => (
                    <button key={to} type="button" role="menuitem" className="conversation-menu-row" onClick={() => { setProfileOpen(false); navigate(to) }}>
                      <Icon size={14} />
                      <span>{label}</span>
                    </button>
                  ))}
                  <div className="profile-menu-divider" />
                  <button
                    type="button"
                    role="menuitem"
                    className="conversation-menu-row"
                    onClick={() => { setProfileOpen(false); setConnectionOpen(true) }}
                    title="Connections, backend and Fusion session status"
                  >
                    <HelpCircle size={14} />
                    <span>Help</span>
                  </button>
                  <button type="button" role="menuitem" className="conversation-menu-row" onClick={toggleTheme}>
                    {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
                    <span>{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>
                  </button>
                </div>
              </>
            )}
            <button
              type="button"
              className="profile-button"
              onClick={() => setProfileOpen((v) => !v)}
              aria-expanded={profileOpen}
              aria-label="Open account menu"
            >
              <div className="user-avatar" title="Current user (demo)">MC</div>
              <span className="profile-copy">
                <strong>M. Chen</strong>
                <small>Forge workspace</small>
              </span>
            </button>
          </div>
        </aside>

        {sidebarOpen && isNarrow && (
          <button type="button" className="mobile-scrim" aria-label="Close navigation" onClick={() => setSidebarOpen(false)} />
        )}

        <main className="main-content">
          <Outlet />
        </main>
      </div>



      <ConnectionDrawer />
    </div>
  )
}