import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { api } from '../api/client'
import {
  demoAgentState,
  demoAssembly,
  demoAudit,
  demoChecks,
  demoOptions,
  demoProjects,
  demoRevisions,
  demoResources,
  demoTools,
} from '../data/demoData'
import type {
  AgentState,
  AppStatePayload,
  AssemblyNode,
  AuditEntry,
  AutonomyMode,
  BackendInfo,
  ChatMessage,
  DesignOption,
  DesignPlan,
  Project,
  ProjectResource,
  Revision,
  VerificationCheck,
} from '../types'

interface AppContextValue {
  projects: Project[]
  activeProject: Project
  activeProjectId: string
  uiEpoch: number
  setActiveProject: (id: string) => void
  addProject: (name: string, domain: string) => string

  resources: ProjectResource[]
  addResource: (file: File) => void
  retryResource: (id: string) => void

  assembly: AssemblyNode[]
  selectedNodeId: string | null
  selectedNode: AssemblyNode | null
  selectNode: (id: string | null) => void
  toggleNodeVisibility: (id: string) => void

  agent: AgentState
  sendMessage: (text: string, sessionId?: string | null) => void
  approvePlan: () => void
  rejectPlan: () => void
  revisePlan: (note: string) => void

  options: DesignOption[]
  checks: VerificationCheck[]
  revisions: Revision[]
  tools: typeof demoTools
  selectedOptionId: string | null
  selectOption: (id: string) => void
  rejectOption: (id: string) => void

  autonomyMode: AutonomyMode
  setAutonomyMode: (mode: AutonomyMode) => void
  audit: AuditEntry[]
  appendAudit: (action: string, detail: string) => void

  backendConnected: boolean
  backendInfo: BackendInfo | null
  stateResolved: boolean
  refresh: () => Promise<void>
  theme: 'dark' | 'light'
  toggleTheme: () => void
  activeConversationId: string | null
  setActiveConversationId: (id: string | null | ((current: string | null) => string | null)) => void
  showOutline: boolean
  setShowOutline: (value: boolean) => void
  sidebarOpen: boolean
  setSidebarOpen: (open: boolean) => void
  connectionOpen: boolean
  setConnectionOpen: (open: boolean) => void
}

const AppContext = createContext<AppContextValue | null>(null)

const timeNow = () =>
  new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false })

const stamp = () => new Date().toISOString()

const initialAgentState = (): AgentState => ({
  runState: 'RECEIVED',
  activeDocument: 'None',
  revision: '—',
  designType: 'Not available',
  units: '—',
  evidence: [],
  plan: null,
  executionProgress: 0,
  verificationSummary: [],
  lastAudit: 'No run recorded.',
  messages: [
    {
      id: `sys_${Date.now()}`,
      role: 'system',
      text: 'DEMO SESSION — no Fusion connection. Plans and progress are simulated in the UI only.',
      at: timeNow(),
      kind: 'note',
    },
  ],
})

function updateNode(nodes: AssemblyNode[], id: string, patch: Partial<AssemblyNode>): AssemblyNode[] {
  return nodes.map((node) => {
    if (node.id === id) return { ...node, ...patch }
    if (node.children) return { ...node, children: updateNode(node.children, id, patch) }
    return node
  })
}

function findNode(nodes: AssemblyNode[], id: string | null): AssemblyNode | null {
  if (!id) return null
  for (const node of nodes) {
    if (node.id === id) return node
    if (node.children) {
      const match = findNode(node.children, id)
      if (match) return match
    }
  }
  return null
}

function kindForExtension(extension: string): ProjectResource['kind'] {
  if (['F3D', 'STEP', 'STP'].includes(extension)) return 'CAD'
  if (['DWG'].includes(extension)) return 'DRAWING'
  if (['XLSX', 'CSV'].includes(extension)) return 'TABLE'
  if (['PNG', 'JPG', 'WEBP'].includes(extension)) return 'IMAGE'
  return 'DOCUMENT'
}

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([])
  const [activeProjectId, setActiveProjectId] = useState('')
  const [uiEpoch, setUiEpoch] = useState(0)

  const [resourcesByProject, setResourcesByProject] = useState<Record<string, ProjectResource[]>>({})
  const [assemblyByProject, setAssemblyByProject] = useState<Record<string, AssemblyNode[]>>({})
  const [agentByProject, setAgentByProject] = useState<Record<string, AgentState>>({})
  const [selectedNodeByProject, setSelectedNodeByProject] = useState<Record<string, string | null>>({})
  const [selectedOptionByProject, setSelectedOptionByProject] = useState<Record<string, string | null>>({})
  const [optionsByProject, setOptionsByProject] = useState<Record<string, DesignOption[]>>({})
  const [checksByProject, setChecksByProject] = useState<Record<string, VerificationCheck[]>>({})
  const [revisionsByProject, setRevisionsByProject] = useState<Record<string, Revision[]>>({})
  const [tools, setTools] = useState(demoTools)
  const [autonomyMode, setAutonomyModeState] = useState<AutonomyMode>('ASK_BEFORE_EDITS')
  const [audit, setAudit] = useState<AuditEntry[]>([])
  const [backendConnected, setBackendConnected] = useState(false)
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  const [showOutline, setShowOutline] = useState(true)
  const [theme, setTheme] = useState<'dark' | 'light'>(() =>
    (localStorage.getItem('forge-theme') as 'dark' | 'light') || 'dark')

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('forge-theme', theme)
  }, [theme])

  const toggleTheme = () => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))
  const [backendInfo, setBackendInfo] = useState<BackendInfo | null>(null)
  const [stateResolved, setStateResolved] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [connectionOpen, setConnectionOpen] = useState(false)

  const timeouts = useRef<number[]>([])
  const intervals = useRef<number[]>([])
  const streamCloser = useRef<(() => void) | null>(null)
  const lastStreamState = useRef<string | null>(null)

  useEffect(() => {
    const pendingTimeouts = timeouts.current
    const pendingIntervals = intervals.current
    const closeStream = streamCloser.current
    return () => {
      pendingTimeouts.forEach(window.clearTimeout)
      pendingIntervals.forEach(window.clearInterval)
      closeStream?.()
    }
  }, [])

  const schedule = useCallback((fn: () => void, delay: number) => {
    const id = window.setTimeout(fn, delay)
    timeouts.current.push(id)
  }, [])

  const applyState = useCallback((payload: AppStatePayload) => {
    setProjects(payload.projects)
    setActiveProjectId((current) =>
      payload.projects.some((project) => project.id === current) ? current : payload.projects[0]?.id ?? current,
    )
    setResourcesByProject(payload.resources)
    setAssemblyByProject(payload.assembly)
    setAgentByProject(payload.agent)
    setOptionsByProject(payload.options)
    setChecksByProject(payload.checks)
    setRevisionsByProject(payload.revisions)
    setTools(payload.tools)
    setAudit(payload.audit)
    setAutonomyModeState(payload.autonomyMode)
    setBackendInfo(payload.backend)
    // No uiEpoch bump here: applyState runs on every poll and remounting the
    // workspace each time resets scroll and shakes the UI during generation.
  }, [])

  const refresh = useCallback(async () => {
    const payload = await api.getState()
    applyState(payload)
    setBackendConnected(true)
  }, [applyState])

  useEffect(() => {
    let cancelled = false
    api.getState()
      .then((payload) => {
        if (cancelled) return
        applyState(payload)
        setBackendConnected(true)
      })
      .catch(() => {
        if (cancelled) return
        // Offline demo fallback: clearly labeled demo data, only when the
        // backend is unreachable. The connected UI never shows fabricated content.
        setProjects(demoProjects)
        setActiveProjectId((current) => (demoProjects.some((p) => p.id === current) ? current : demoProjects[0].id))
        setResourcesByProject(demoResources)
        setAssemblyByProject(demoAssembly)
        setAgentByProject(demoAgentState)
        setOptionsByProject(demoOptions)
        setChecksByProject(demoChecks)
        setRevisionsByProject(demoRevisions)
        setAudit(demoAudit)
        setBackendConnected(false)
      })
      .finally(() => {
        if (!cancelled) setStateResolved(true)
      })
    return () => { cancelled = true }
  }, [applyState])

  // Live run transitions over SSE (PRD 07). Each distinct state triggers a
  // state refresh; the stream closes itself on terminal states.
  const trackRun = useCallback((runId: string | null | undefined) => {
    if (!runId || !backendConnected) return
    streamCloser.current?.()
    lastStreamState.current = null
    streamCloser.current = api.streamRunEvents(runId, (event) => {
      if (event.state && event.state !== lastStreamState.current) {
        lastStreamState.current = event.state
        void refresh().catch(() => undefined)
      }
      if (event.terminal) {
        streamCloser.current?.()
        streamCloser.current = null
      }
    })
  }, [backendConnected, refresh])

  const EMPTY_PROJECT: Project = {
    id: '', name: backendConnected ? 'No project yet' : 'Offline demo', domain: '', description: '',
    owner: '', collaborators: [], status: 'ACTIVE', fusionState: 'DISCONNECTED', pendingReviews: 0,
    updatedAt: '', activity: [],
  }
  const activeProject = useMemo(
    () => projects.find((project) => project.id === activeProjectId) ?? projects[0] ?? EMPTY_PROJECT,
    [projects, activeProjectId, backendConnected],
  )

  const resources = resourcesByProject[activeProjectId] ?? []
  const assembly = useMemo(
    () => assemblyByProject[activeProjectId] ?? [],
    [assemblyByProject, activeProjectId],
  )
  const agent = agentByProject[activeProjectId] ?? initialAgentState()
  const options = optionsByProject[activeProjectId] ?? []
  const checks = checksByProject[activeProjectId] ?? []
  const revisions = revisionsByProject[activeProjectId] ?? []
  const selectedNodeId = selectedNodeByProject[activeProjectId] ?? null
  const selectedNode = useMemo(() => findNode(assembly, selectedNodeId), [assembly, selectedNodeId])
  const selectedOptionId = selectedOptionByProject[activeProjectId] ?? null

  const appendAudit = useCallback((action: string, detail: string) => {
    setAudit((previous) => [
      {
        id: `aud_${Date.now()}_${previous.length}`,
        at: stamp(),
        actor: backendConnected ? 'Current user' : 'Current user (demo)',
        action,
        detail,
        simulationOnly: !backendConnected,
      },
      ...previous,
    ])
    if (backendConnected) {
      void api.appendAudit(action, detail, activeProjectId).catch(() => undefined)
    }
  }, [activeProjectId, backendConnected])

  const patchAgent = useCallback((projectId: string, updater: (current: AgentState) => AgentState) => {
    setAgentByProject((previous) => {
      const current = previous[projectId] ?? initialAgentState()
      return { ...previous, [projectId]: updater(current) }
    })
  }, [])

  const appendMessage = useCallback((projectId: string, message: ChatMessage) => {
    patchAgent(projectId, (current) => ({
      ...current,
      messages: [...current.messages, message],
    }))
  }, [patchAgent])

  const setActiveProject = useCallback((id: string) => {
    if (id === activeProjectId) return
    setActiveProjectId(id)
    setSelectedNodeByProject((previous) => ({ ...previous, [id]: null }))
    setSidebarOpen(false)
    setConnectionOpen(false)
    setUiEpoch((value) => value + 1)
  }, [activeProjectId])

  const addProject = useCallback((name: string, domain: string) => {
    if (backendConnected) {
      void api.createProject(name, domain)
        .then(async (project) => {
          await refresh()
          setActiveProjectId(project.id)
          setUiEpoch((value) => value + 1)
        })
        .catch((error: Error) => appendAudit('PROJECT_CREATE_FAILED', error.message))
      return ''
    }
    const id = `proj_${Date.now()}`
    const project: Project = {
      id,
      name,
      domain: domain || 'General engineering',
      description: 'New project. No resources or conversations yet.',
      owner: 'Current user',
      collaborators: [],
      status: 'ACTIVE',
      fusionState: 'DISCONNECTED',
      pendingReviews: 0,
      updatedAt: stamp(),
      activity: [{ id: `act_${Date.now()}`, text: 'Project created (demo)', at: timeNow(), kind: 'success' }],
    }
    setProjects((previous) => [project, ...previous])
    setResourcesByProject((previous) => ({ ...previous, [id]: [] }))
    setAssemblyByProject((previous) => ({ ...previous, [id]: [] }))
    setAgentByProject((previous) => ({ ...previous, [id]: initialAgentState() }))
    setSelectedNodeByProject((previous) => ({ ...previous, [id]: null }))
    appendAudit('PROJECT_CREATED', `${id} · demo workspace`)
    setActiveProjectId(id)
    setUiEpoch((value) => value + 1)
    return id
  }, [appendAudit, backendConnected, refresh])

  const addResource = useCallback((file: File) => {
    const projectId = activeProjectId
    if (backendConnected) {
      void api.uploadResource(projectId, file)
        .then(() => refresh())
        .catch((error: Error) => appendAudit('RESOURCE_UPLOAD_FAILED', error.message))
      return
    }
    const extension = file.name.split('.').pop()?.toUpperCase() ?? 'TXT'
    const id = `res_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`
    const entry: ProjectResource = {
      id,
      projectId,
      filename: file.name,
      kind: kindForExtension(extension),
      extension,
      sizeLabel: formatSize(file.size),
      uploader: 'Current user',
      revision: 'R01',
      status: 'UPLOADED',
      uploadedAt: stamp(),
      detail: 'Queued for demo processing. File contents are not read or stored.',
    }
    setResourcesByProject((previous) => ({
      ...previous,
      [projectId]: [entry, ...(previous[projectId] ?? [])],
    }))
    schedule(() => {
      setResourcesByProject((previous) => ({
        ...previous,
        [projectId]: (previous[projectId] ?? []).map((item) =>
          item.id === id ? { ...item, status: 'PROCESSING' } : item,
        ),
      }))
    }, 600)
    schedule(() => {
      setResourcesByProject((previous) => ({
        ...previous,
        [projectId]: (previous[projectId] ?? []).map((item) =>
          item.id === id ? { ...item, status: 'INDEXED', detail: 'Demo indexing complete. No parser was run.' } : item,
        ),
      }))
    }, 1800)
  }, [activeProjectId, appendAudit, backendConnected, refresh, schedule])

  const retryResource = useCallback((id: string) => {
    const projectId = activeProjectId
    if (backendConnected) {
      void api.retryResource(id)
        .then(() => refresh())
        .catch((error: Error) => appendAudit('RESOURCE_RETRY_FAILED', error.message))
      return
    }
    setResourcesByProject((previous) => ({
      ...previous,
      [projectId]: (previous[projectId] ?? []).map((item) =>
        item.id === id ? { ...item, status: 'PROCESSING', error: undefined } : item,
      ),
    }))
    schedule(() => {
      setResourcesByProject((previous) => ({
        ...previous,
        [projectId]: (previous[projectId] ?? []).map((item) =>
          item.id === id
            ? { ...item, status: 'INDEXED', error: undefined, detail: 'Demo retry complete. No parser was run.' }
            : item,
        ),
      }))
    }, 1100)
  }, [activeProjectId, appendAudit, backendConnected, refresh, schedule])

  const selectNode = useCallback((id: string | null) => {
    setSelectedNodeByProject((previous) => ({ ...previous, [activeProjectId]: id }))
  }, [activeProjectId])

  const toggleNodeVisibility = useCallback((id: string) => {
    setAssemblyByProject((previous) => ({
      ...previous,
      [activeProjectId]: updateNode(previous[activeProjectId] ?? [], id, {
        visible: !(findNode(previous[activeProjectId] ?? [], id)?.visible ?? true),
      }),
    }))
  }, [activeProjectId])

  const sendMessage = useCallback((text: string, sessionId?: string | null) => {
    const trimmed = text.trim()
    if (!trimmed) return
    const projectId = activeProjectId
    if (backendConnected) {
      appendMessage(projectId, { id: `u_${Date.now()}`, role: 'user', text: trimmed, at: timeNow() })
      patchAgent(projectId, (current) => ({ ...current, runState: 'UNDERSTANDING' }))
      void api.startRun(projectId, trimmed, selectedNodeId, sessionId)
        .then((run) => {
          refresh()
          trackRun(run.id)
        })
        .catch((error: Error) => {
          appendMessage(projectId, {
            id: `e_${Date.now()}`, role: 'system', text: `Run rejected: ${error.message}`, at: timeNow(), kind: 'note',
          })
          patchAgent(projectId, (current) => ({ ...current, runState: 'RECEIVED' }))
        })
      return
    }
    appendMessage(projectId, { id: `u_${Date.now()}`, role: 'user', text: trimmed, at: timeNow() })
    patchAgent(projectId, (current) => ({ ...current, runState: 'UNDERSTANDING' }))

    schedule(() => {
      patchAgent(projectId, (current) => ({ ...current, runState: 'INSPECTING_CONTEXT' }))
      appendMessage(projectId, {
        id: `a_${Date.now()}_1`,
        role: 'agent',
        text: 'I restate the goal as a bounded engineering change. Demo inspection only — no live Fusion document was read and no evidence was retrieved from a server.',
        at: timeNow(),
        kind: 'text',
      })
    }, 650)

    schedule(() => {
      patchAgent(projectId, (current) => {
        const hasPendingPlan = current.plan?.approvalState === 'PENDING'
        if (!hasPendingPlan) {
          const plan: DesignPlan = {
            ...demoAgentState.proj_001.plan!,
            id: `plan_${Date.now()}`,
            goal: trimmed,
            planHash: `sha256:${Math.random().toString(16).slice(2, 8)}…demo`,
            batchHash: `sha256:${Math.random().toString(16).slice(2, 8)}…demo`,
            approvalState: 'PENDING',
          }
          return { ...current, plan, runState: 'AWAITING_APPROVAL' }
        }
        return { ...current, runState: 'AWAITING_APPROVAL' }
      })
      appendMessage(projectId, {
        id: `a_${Date.now()}_2`,
        role: 'agent',
        text: hasPlanMessage(projectId, agentByProject),
        at: timeNow(),
        kind: 'plan',
      })
      appendAudit('PLAN_CREATED', 'UI demo plan · no server record, no command dispatched')
    }, 1400)
  }, [activeProjectId, appendAudit, appendMessage, backendConnected, patchAgent, refresh, schedule, agentByProject, selectedNodeId, trackRun])

  const approvePlan = useCallback(() => {
    const projectId = activeProjectId
    const current = agentByProject[projectId]
    if (autonomyMode === 'READ_ONLY') {
      appendMessage(projectId, {
        id: `s_${Date.now()}`,
        role: 'system',
        text: 'Read-only mode blocks writes. No plan was approved and no command was dispatched.',
        at: timeNow(),
        kind: 'note',
      })
      return
    }
    if (!current.plan || current.plan.approvalState !== 'PENDING') {
      appendMessage(projectId, {
        id: `s_${Date.now()}`,
        role: 'system',
        text: 'No pending plan to approve. Approval is bound to a plan hash; a revised plan requires new approval.',
        at: timeNow(),
        kind: 'note',
      })
      return
    }
    if (backendConnected) {
      void api.approvePlan(current.plan.id)
        .then(() => {
          refresh()
          trackRun(current.runId)
        })
        .catch((error: Error) => {
          appendMessage(projectId, {
            id: `e_${Date.now()}`, role: 'system', text: `Approval rejected: ${error.message}`, at: timeNow(), kind: 'note',
          })
        })
      return
    }
    patchAgent(projectId, (agentState) => ({
      ...agentState,
      plan: agentState.plan ? { ...agentState.plan, approvalState: 'APPROVED' } : null,
      runState: 'APPROVED',
      lastAudit: 'UI-only approval. No server-side approval record created.',
    }))
    appendAudit('APPROVAL_REQUESTED', `${current.plan.id} · ${current.plan.planHash} · UI only`)
    appendMessage(projectId, {
      id: `s_${Date.now()}`,
      role: 'system',
      text: 'UI-only approval recorded. No Fusion command was dispatched and no execution receipt exists.',
      at: timeNow(),
      kind: 'note',
    })

    schedule(() => patchAgent(projectId, (state) => ({ ...state, runState: 'EXECUTING' })), 500)
    schedule(() => {
      appendMessage(projectId, {
        id: `p_${Date.now()}`,
        role: 'agent',
        text: 'SIMULATED EXECUTION — progress shown for interface review only. No typed CAD command was sent to Fusion.',
        at: timeNow(),
        kind: 'progress',
      })
    }, 700)
    const progressId = window.setInterval(() => {
      patchAgent(projectId, (state) => {
        const next = Math.min(100, state.executionProgress + 20)
        return { ...state, executionProgress: next }
      })
    }, 500)
    intervals.current.push(progressId)
    schedule(() => {
      window.clearInterval(progressId)
      patchAgent(projectId, (state) => ({
        ...state,
        executionProgress: 100,
        runState: 'VERIFYING',
      }))
    }, 3300)
    schedule(() => {
      patchAgent(projectId, (state) => ({
        ...state,
        runState: 'COMPLETED',
        verificationSummary: [
          'Feature health — NOT_RUN (no receipt)',
          'Body count — NOT_RUN (no receipt)',
          'Bounding box — NOT_RUN (no receipt)',
          'CAE / engineering — NOT_SUPPORTED (no solver)',
        ],
      }))
      appendMessage(projectId, {
        id: `v_${Date.now()}`,
        role: 'agent',
        text: 'Demo run complete. All checks are NOT_RUN or NOT_SUPPORTED because no CAD operation actually executed. Do not treat this as a verified model.',
        at: timeNow(),
        kind: 'verification',
      })
    }, 4200)
  }, [activeProjectId, agentByProject, appendAudit, appendMessage, backendConnected, patchAgent, refresh, schedule, autonomyMode, trackRun])

  const rejectPlan = useCallback(() => {
    const projectId = activeProjectId
    const planId = agentByProject[projectId]?.plan?.id
    if (backendConnected && planId) {
      void api.rejectPlan(planId)
        .then(() => refresh())
        .catch((error: Error) => appendAudit('PLAN_REJECT_FAILED', error.message))
      return
    }
    patchAgent(projectId, (state) => ({
      ...state,
      plan: state.plan ? { ...state.plan, approvalState: 'REJECTED' } : null,
      runState: 'REVIEW_REQUIRED',
    }))
    appendMessage(projectId, {
      id: `r_${Date.now()}`,
      role: 'system',
      text: 'Plan rejected. No command was dispatched. A revised plan requires a new approval.',
      at: timeNow(),
      kind: 'note',
    })
    appendAudit('PLAN_REJECTED', 'UI only · no command dispatched')
  }, [activeProjectId, agentByProject, appendAudit, appendMessage, backendConnected, patchAgent, refresh])

  const revisePlan = useCallback((note: string) => {
    const projectId = activeProjectId
    const planId = agentByProject[projectId]?.plan?.id
    if (backendConnected && planId) {
      void api.revisePlan(planId, note)
        .then(() => refresh())
        .catch((error: Error) => appendAudit('PLAN_REVISE_FAILED', error.message))
      return
    }
    patchAgent(projectId, (state) => ({
      ...state,
      plan: state.plan ? { ...state.plan, approvalState: 'INVALIDATED' } : null,
      runState: 'CLARIFICATION_REQUIRED',
    }))
    appendMessage(projectId, {
      id: `rv_${Date.now()}`,
      role: 'system',
      text: `Plan invalidated for revision. ${note || 'Provide the change and a new plan will be created.'} Previous approval no longer applies.`,
      at: timeNow(),
      kind: 'note',
    })
    appendAudit('PLAN_INVALIDATED', 'UI only · approval invalidated')
  }, [activeProjectId, agentByProject, appendAudit, appendMessage, backendConnected, patchAgent, refresh])

  const selectOption = useCallback((id: string) => {
    setSelectedOptionByProject((previous) => ({ ...previous, [activeProjectId]: id }))
    if (backendConnected) {
      void api.selectOption(id)
        .then(() => refresh())
        .catch((error: Error) => appendAudit('OPTION_SELECT_FAILED', error.message))
      return
    }
    appendAudit('OPTION_SELECTED', `${id} · demo option, no plan generated`)
  }, [activeProjectId, appendAudit, backendConnected, refresh])

  const rejectOption = useCallback((id: string) => {
    if (backendConnected) {
      void api.rejectOption(id)
        .then(() => refresh())
        .catch((error: Error) => appendAudit('OPTION_REJECT_FAILED', error.message))
      return
    }
    appendAudit('OPTION_REJECTED', `${id} · demo option`)
  }, [appendAudit, backendConnected, refresh])

  const setAutonomyMode = useCallback((mode: AutonomyMode) => {
    setAutonomyModeState(mode)
    if (backendConnected) {
      void api.setAutonomy(mode)
        .then(() => refresh())
        .catch((error: Error) => appendAudit('AUTONOMY_MODE_FAILED', error.message))
      return
    }
    appendAudit('AUTONOMY_MODE_CHANGED', `${mode} · UI only`)
  }, [appendAudit, backendConnected, refresh])

  const value: AppContextValue = {
    projects,
    activeProject,
    activeProjectId,
    uiEpoch,
    setActiveProject,
    addProject,
    resources,
    addResource,
    retryResource,
    assembly,
    selectedNodeId,
    selectedNode,
    selectNode,
    toggleNodeVisibility,
    agent,
    sendMessage,
    approvePlan,
    rejectPlan,
    revisePlan,
    options,
    checks,
    revisions,
    tools,
    selectedOptionId,
    selectOption,
    rejectOption,
    autonomyMode,
    setAutonomyMode,
    audit,
    appendAudit,
    backendConnected,
    backendInfo,
    stateResolved,
    refresh,
    theme,
    toggleTheme,
    activeConversationId,
    setActiveConversationId,
    showOutline,
    setShowOutline,
    sidebarOpen,
    setSidebarOpen,
    connectionOpen,
    setConnectionOpen,
  }

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}

function hasPlanMessage(projectId: string, states: Record<string, AgentState>) {
  return states[projectId]?.plan
    ? 'The reviewable plan is still on the card below. Approval must bind to its exact hash and expected revision.'
    : 'A demo plan has been prepared below. Review the assumptions and targets before any approval.'
}

export function useApp() {
  const context = useContext(AppContext)
  if (!context) throw new Error('useApp must be used inside AppProvider')
  return context
}
