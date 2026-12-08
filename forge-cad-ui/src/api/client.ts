import type {
  AgentRunState,
  LiveModelStats,
  RunSummary,
  RunTrace,
  AppStatePayload,
  AutonomyMode,
  LlmSettingsStatus,
  Project,
  ToolEntry,
  ConversationMessage,
  EngineeringContextPayload,
  OperationRecord,
  ChatSession,
  SessionMessagesPayload,
  CalculatedMetric,
  ConstraintFinding,
  ImpactReport,
  ParameterDetail,
  ParameterListing,
} from '../types'

const BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (typeof fetch !== 'function') throw new ApiError(0, 'NO_FETCH', 'fetch is unavailable')
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      'X-Forge-User': 'usr_owner',
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...init?.headers,
    },
  })
  if (!response.ok) {
    let detail = response.statusText
    let code = 'REQUEST_FAILED'
    try {
      const payload = await response.json() as { error?: string; detail?: string }
      code = payload.error ?? code
      detail = payload.detail ?? detail
    } catch {
      // keep the status text
    }
    throw new ApiError(response.status, code, detail)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

function json(body: unknown): RequestInit {
  return { method: 'POST', body: JSON.stringify(body) }
}

export interface NpcgeSessionPayload {
  sessionId: string
  state: string
  documentName?: string
  planValidated?: boolean
  intent?: { requirements?: Record<string, number>; missingInformation?: string[] }
  plan?: { assumptions?: string[]; operations?: { id: string; type: string }[] }
  operationReceipts?: { operation: string; operationId: string; status: string; attempt: number }[]
  verification?: {
    dimensionChecks?: Record<string, { required?: number; measured?: number; status?: string }>
    holeCheck?: { requiredCount?: number; measuredCount?: number; status?: string }
    volumeCheck?: { expected_mm3?: number; measured_mm3?: number; status?: string }
    parameterCheck?: { verified?: boolean }
    featureHealth?: { allHealthy?: boolean; features?: { name?: string; health?: string }[] }
    status?: string
  }
  parameterVerification?: { verified?: boolean; requested?: string; actual?: string }
}

export interface IsolationCapabilities {
  verdict: 'COPY_CAPABLE' | 'COPY_UNAVAILABLE'
  live: boolean
  document?: { name?: string; versionId?: string }
  isSaved?: boolean
  sourceSafe?: boolean
  reason?: string
  operations?: Record<string, boolean>
}

export interface IsolationVerification {
  identity?: string
  structural?: string
  mutationTest?: string
  sourceIntegrity?: { unchanged?: boolean; before?: unknown; after?: unknown }
}

export interface IsolationCopy {
  copyId: string
  simulationDocumentId?: string
  copyStrategy?: string
  copyStatus?: string
  isolationStatus?: string
  structuralVerificationStatus?: string
  mutationTestStatus?: string
  copyLocation?: string
  verificationReport?: { finalStatus?: string } | null
}

export interface SimulationResultPayload {
  id: string
  state: string
  isolation?: string
  sourceRevision?: string
  report?: {
    isolation?: { status: string; copyDocument?: { name: string }; appliedChanges?: { name: string; verification?: { requested?: string; actual?: string; verified?: boolean } }[]; blockedChanges?: { name: string; reason: string }[] }
    baseline?: { revision?: string; bodyGeometry?: { bodies?: { name: string; volume_cm3?: number; area_cm2?: number; bbox_mm?: number[]; faceCount?: number; edgeCount?: number; isSolid?: boolean; material?: string }[] } }
    geometryComparison?: { status: string; bodyComparison?: { status?: string; bodies?: { body?: string; status?: string; volumeBefore_cm3?: number; volumeAfter_cm3?: number; volumeDelta_cm3?: number; areaDelta_cm2?: number; bboxDelta_mm?: number[]; faceCountDelta?: number; edgeCountDelta?: number }[] } }
    massComparison?: { status?: string; measuredBefore?: { assemblyMassKg?: number }; measuredAfter?: { assemblyMassKg?: number; cog_cm?: number[] }; assemblyComparison?: { assemblyMassBeforeKg?: number; assemblyMassAfterKg?: number; massDeltaKg?: number; massDeltaPercent?: number; cogDisplacementCm?: number } }
    simulatedFeatureHealth?: { healthCounts?: Record<string, number>; features?: { name?: string; health?: string }[] }
    impactSubgraph?: { seedParameters?: string[]; labels?: Record<string, string> }
    spatialIntelligence?: {
      status?: string
      coverage?: { occurrencesDiscovered?: number; bodiesExtracted?: number; failures?: number; complete?: boolean }
      sourceToCopyMapping?: { matches?: { sourceId?: string; copyId?: string; confidence?: string }[]; unmatched_source?: string[]; unmatched_copy?: string[]; ambiguous?: string[] }
      bodyComparison?: { status?: string; bodies?: { body?: string; status?: string; volumeDelta_cm3?: number; areaDelta_cm2?: number; massDelta_kg?: number; confidence?: string }[] }
      candidates?: { baseline?: { idA?: string; idB?: string; status?: string; bbox_gap_mm?: number }[]; simulated?: { idA?: string; idB?: string; status?: string; bbox_gap_mm?: number }[] }
      interferencePairs?: { pair?: string[]; classification?: string; baseline_volume_cm3?: number; simulated_volume_cm3?: number; volumeDelta_cm3?: number; contactType?: string }[]
      clearanceResults?: { interfaceId?: string; baseline_mm?: number; simulated_mm?: number; requiredMin_mm?: number; classification?: string; status?: string }[]
      writeOutcome?: string
    }
    engineeringImpactReport?: {
      changeRequest?: { originalValue?: number | null; proposedValue?: string; actualSimulatedValue?: string | null; verification?: { verified?: boolean } }
      isolation?: { isolationStatus?: string; sourceDocumentUnchanged?: boolean }
      verification?: { parameterVerified?: boolean; sourceIntegrityVerification?: { status?: string } }
      recommendations?: string[]
    }
    sourceIntegrityVerification?: { status?: string; unchanged?: boolean }
    recommendedActions?: string[]
  }
}

export interface IsolationResultPayload {
  simulationId: string
  pipeline: { status: string; copyDocument?: { name: string }; strategy?: string; reason?: string }
  verification: { status: string; verification?: IsolationVerification; report?: unknown } | null
  copy: IsolationCopy | null
}

export interface IsolationReportPayload {
  simulationId: string
  isolationStatus?: string
  copy: IsolationCopy | null
}

export interface SimulationReportPayload {
  simulationId: string
  isolation: { status: string; reason?: string; copyDocument?: { name: string } }
  geometryComparison?: { status: string }
  massComparison?: { status: string }
}

export interface AgentRunPayload {
  id: string
  projectId: string
  runState: AgentRunState
  message: string
  plan: AppStatePayload['agent'][string]['plan'] | null
  messages: AppStatePayload['agent'][string]['messages']
}

export interface RunEventPayload {
  state: string
  message?: string
  terminal?: boolean
}

export function streamRunEvents(runId: string, onEvent: (event: RunEventPayload) => void): () => void {
  if (typeof EventSource !== 'function') return () => undefined
  const source = new EventSource(`${BASE}/agent-runs/${runId}/stream`)
  source.onmessage = (event) => {
    try {
      onEvent(JSON.parse(event.data) as RunEventPayload)
    } catch {
      // ignore malformed frames; the next poll or refresh will resync
    }
  }
  source.onerror = () => source.close()
  return () => source.close()
}

export const api = {
  isolationCapabilities: (projectId: string) =>
    request<IsolationCapabilities>(`/projects/${projectId}/isolation/capabilities`),
  createSimulation: (projectId: string, changes: { name: string; value: number; unit: string }[], chatSessionId?: string | null) =>
    request<SimulationReportPayload>(`/projects/${projectId}/simulations`, json({ changes, chatSessionId })),
  isolateSimulation: (projectId: string, simId: string) =>
    request<IsolationResultPayload>(`/projects/${projectId}/simulations/${simId}/isolate`, { method: 'POST', body: JSON.stringify({}) }),
  isolationReport: (projectId: string, simId: string) =>
    request<IsolationReportPayload>(`/projects/${projectId}/simulations/${simId}/isolation`),
  simulationReport: (simId: string) =>
    request<SimulationResultPayload>(`/simulations/${simId}`),
  cadGenerate: (projectId: string, request: string, chatSessionId?: string | null) =>
    request<NpcgeSessionPayload>(`/projects/${projectId}/cad-generate`, json({ request, chatSessionId })),
  cadGeneration: (projectId: string, sessionId: string) =>
    request<NpcgeSessionPayload>(`/projects/${projectId}/cad-generations/${sessionId}`),
  cadParametricEdit: (projectId: string, sessionId: string, parameter: string, value: number) =>
    request<NpcgeSessionPayload>(`/projects/${projectId}/cad-generations/${sessionId}/parametric-edit`,
      json({ parameter, value })),
  discardSimulationCopy: (projectId: string, simId: string) =>
    request<{ status: string; note?: string; simulationDocumentId?: string }>(`/projects/${projectId}/simulations/${simId}/discard-copy`, { method: 'POST', body: JSON.stringify({}) }),
  closeSimulationCopy: (projectId: string, simId: string) =>
    request<{ status: string; note?: string }>(`/projects/${projectId}/simulations/${simId}/close-copy`, { method: 'POST', body: JSON.stringify({}) }),
  getState: () => request<AppStatePayload>('/state'),
  createProject: (name: string, domain: string) => request<Project>('/projects', json({ name, domain })),
  archiveProject: (projectId: string) => request<{ id: string; status: string }>(`/projects/${projectId}/archive`, { method: 'POST' }),
  uploadResource: (projectId: string, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request(`/projects/${projectId}/resources`, { method: 'POST', body })
  },
  retryResource: (resourceId: string) => request(`/resources/${resourceId}/retry-processing`, { method: 'POST' }),
  startRun: (projectId: string, message: string, selectedNodeId: string | null, sessionId?: string | null) =>
    request<AgentRunPayload>(`/projects/${projectId}/agent-runs`, json({ message, selectedNodeId: selectedNodeId ?? null, sessionId: sessionId ?? null })),
  approvePlan: (planId: string) => request(`/plans/${planId}/approve`, json({})),
  rejectPlan: (planId: string, note = '') => request(`/plans/${planId}/reject`, json({ note })),
  revisePlan: (planId: string, note: string) => request(`/plans/${planId}/revise`, json({ note })),
  selectOption: (optionId: string) => request(`/options/${optionId}/select`, { method: 'POST' }),
  rejectOption: (optionId: string) => request(`/options/${optionId}/reject`, { method: 'POST' }),
  setAutonomy: (mode: AutonomyMode) => request<{ mode: AutonomyMode }>('/governance/autonomy', { method: 'PUT', body: JSON.stringify({ mode }) }),
  appendAudit: (action: string, detail: string, projectId?: string) => request('/audit', json({ action, detail, projectId: projectId ?? null })),
  listTools: () => request<ToolEntry[]>('/governance/tools'),
  connectorStatus: () => request<{ mode: string; state: string; boundTo?: string; liveFusion: boolean; detail: string }>('/connector/status'),
  streamRunEvents: (runId: string, onEvent: (event: RunEventPayload) => void) => streamRunEvents(runId, onEvent),
  listRuns: (projectId: string) => request<RunSummary[]>(`/projects/${projectId}/agent-runs`),
  getRun: (runId: string) => request<AgentRunPayload>(`/agent-runs/${runId}`),
  chatSessions: (projectId: string) => request<ChatSession[]>(`/projects/${projectId}/chat-sessions`),
  createChatSession: (projectId: string, title: string) => request<ChatSession>(`/projects/${projectId}/chat-sessions`, json({ title })),
  renameChatSession: (sessionId: string, title: string) => request<ChatSession>(`/chat-sessions/${sessionId}`, { ...json({ title }), method: 'PATCH' }),
  pinChatSession: (sessionId: string, pinned: boolean) => request<ChatSession>(`/chat-sessions/${sessionId}`, { ...json({ pinned }), method: 'PATCH' }),
  syncParameters: (projectId: string) => request<{ synced: boolean; reason?: string; report?: unknown }>(`/projects/${projectId}/parameters/sync`, { method: 'POST' }),
  parameters: (projectId: string, query: Record<string, string | number | undefined> = {}) => {
    const search = new URLSearchParams()
    Object.entries(query).forEach(([key, value]) => { if (value !== undefined && value !== '') search.set(key, String(value)) })
    const qs = search.toString()
    return request<ParameterListing>(`/projects/${projectId}/parameters${qs ? `?${qs}` : ''}`)
  },
  parameterDetail: (parameterId: string) => request<ParameterDetail>(`/parameters/${parameterId}`),
  proposeParameterChange: (projectId: string, changes: { name: string; value: number; unit: string }[]) =>
    request<{ blocked: boolean; findings: ConstraintFinding[]; disclaimer: string }>(`/projects/${projectId}/parameters/propose`, json({ changes })),
  applyParameterChange: (projectId: string, changes: { name: string; value: number; unit: string }[], expectedRevision?: string) =>
    request<{ executed: boolean; reason?: string; verification?: string; mode?: string }>(
      `/projects/${projectId}/parameters/apply`, json({ changes, expectedRevision })),
  calculatedMetrics: (projectId: string) => request<CalculatedMetric[]>(`/projects/${projectId}/metrics`),
  analyzeImpact: (projectId: string, changes: { name: string; value: number; unit: string }[], chatSessionId?: string | null) =>
    request<ImpactReport>(`/projects/${projectId}/impact`, json({ changes, chatSessionId })),
  deleteChatSession: (sessionId: string) => request<{ deleted: string }>(`/chat-sessions/${sessionId}`, { method: 'DELETE' }),
  sessionMessages: (sessionId: string) => request<SessionMessagesPayload>(`/chat-sessions/${sessionId}/messages`),
  conversation: (projectId: string) => request<ConversationMessage[]>(`/projects/${projectId}/conversation`),
  fusionLiveModel: () => request<LiveModelStats>('/fusion/live-model'),
  engineeringContext: (projectId: string) => request<EngineeringContextPayload>(`/projects/${projectId}/engineering`),
  operationsHistory: (projectId: string) => request<OperationRecord[]>(`/projects/${projectId}/operations`),
  runTrace: (runId: string) => request<RunTrace>(`/agent-runs/${runId}/trace`),
  getLlmSettings: () => request<LlmSettingsStatus>('/governance/llm'),
  saveLlmSettings: (baseUrl: string, apiKey: string, model: string) =>
    request<LlmSettingsStatus>('/governance/llm', { method: 'PUT', body: JSON.stringify({ baseUrl, apiKey, model }) }),
  clearLlmSettings: () => request<LlmSettingsStatus>('/governance/llm', { method: 'DELETE' }),
}
