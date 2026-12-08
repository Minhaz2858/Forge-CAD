export type FusionSessionState =
  | 'NOT_INSTALLED'
  | 'INSTALLED'
  | 'STARTING'
  | 'DISCONNECTED'
  | 'AUTHENTICATING'
  | 'CONNECTED'
  | 'FUSION_NOT_RUNNING'
  | 'NO_ACTIVE_DOCUMENT'
  | 'DOCUMENT_UNSUPPORTED'
  | 'BUSY'
  | 'EXECUTING'
  | 'ERROR'

export type AutonomyMode = 'READ_ONLY' | 'ASK_BEFORE_EDITS' | 'AUTO_ALLOWLISTED'

export type AgentRunState =
  | 'RECEIVED'
  | 'UNDERSTANDING'
  | 'INSPECTING_CONTEXT'
  | 'RETRIEVING_EVIDENCE'
  | 'CLARIFICATION_REQUIRED'
  | 'PLANNING'
  | 'PLAN_VALIDATION'
  | 'AWAITING_APPROVAL'
  | 'APPROVED'
  | 'EXECUTING'
  | 'EXECUTION_FAILED'
  | 'VERIFYING'
  | 'REVIEW_REQUIRED'
  | 'COMPLETED'
  | 'CANCELLED'

export type VerificationStatus =
  | 'PASSED'
  | 'FAILED'
  | 'WARNING'
  | 'NOT_RUN'
  | 'NOT_SUPPORTED'
  | 'BLOCKED'
  | 'INCONCLUSIVE'

export type RevisionLifecycle =
  | 'WORKING'
  | 'PENDING_REVIEW'
  | 'ACCEPTED'
  | 'REJECTED'
  | 'SUPERSEDED'
  | 'RESTORED'

export type ResourceStatus = 'UPLOADED' | 'PROCESSING' | 'INDEXED' | 'FAILED'

export interface ActivityItem {
  id: string
  text: string
  at: string
  kind: 'info' | 'success' | 'warning'
}

export interface Project {
  id: string
  name: string
  domain: string
  description: string
  owner: string
  collaborators: string[]
  status: 'ACTIVE' | 'ARCHIVED'
  fusionState: FusionSessionState
  pendingReviews: number
  updatedAt: string
  activity: ActivityItem[]
}

export interface ProjectResource {
  id: string
  projectId: string
  filename: string
  kind: 'CAD' | 'DOCUMENT' | 'TABLE' | 'DRAWING' | 'IMAGE'
  extension: string
  sizeLabel: string
  uploader: string
  revision: string
  status: ResourceStatus
  uploadedAt: string
  error?: string
  detail?: string
}

export interface AssemblyNode {
  id: string
  name: string
  entityType:
    | 'DOCUMENT'
    | 'COMPONENT_DEFINITION'
    | 'OCCURRENCE'
    | 'BODY'
    | 'FEATURE'
    | 'PARAMETER'
  occurrencePath?: string[]
  visible: boolean
  selected?: boolean
  children?: AssemblyNode[]
  token?: string
  units?: string
  value?: string
}

export interface EvidenceCard {
  id: string
  source: string
  locator: string
  quote: string
  kind: 'REQUIREMENT' | 'DRAWING' | 'REPORT' | 'CAD'
  confidence: 'DIRECT' | 'SUPPORTING' | 'WEAK'
}

export interface PlanOperation {
  id: string
  operation: string
  version: string
  target: string
  parameters: string
  riskTier: 0 | 1 | 2 | 3
}

export interface DesignPlan {
  id: string
  goal: string
  target: string
  understanding: string
  requirements: string[]
  protectedRefs: string[]
  operations: PlanOperation[]
  assumptions: string[]
  verificationSteps: string[]
  planHash: string
  batchHash: string
  expectedRevision: string
  expiresAt: string
  riskTier: 0 | 1 | 2 | 3
  approvalState: 'PENDING' | 'APPROVED' | 'REJECTED' | 'INVALIDATED'
}

export interface ChatMessage {
  id: string
  role: 'user' | 'agent' | 'system'
  text: string
  at: string
  kind?: 'text' | 'clarification' | 'plan' | 'progress' | 'verification' | 'note'
}

export interface AgentState {
  messages: ChatMessage[]
  runState: AgentRunState
  runId?: string | null
  activeDocument: string
  revision: string
  designType: string
  units: string
  evidence: EvidenceCard[]
  plan: DesignPlan | null
  executionProgress: number
  verificationSummary: string[]
  lastAudit: string
}

export interface LlmSettingsStatus {
  configured: boolean
  source: 'settings' | 'env' | 'none'
  baseUrl: string
  model: string
  apiKeyMasked: string
}

export interface OptionMetric {
  id: string
  label: string
  value: string
  provenance: 'MEASURED' | 'ESTIMATE' | 'NOT_ASSESSED'
}

export interface DesignOption {
  id: string
  name: string
  approach: string
  rationale: string
  targetComponents: string[]
  assumptions: string[]
  risks: string[]
  manufacturing: string
  evidence: string
  feasibility: string
  verification: string
  coverage: number
  metrics: OptionMetric[]
  status: 'AVAILABLE' | 'SELECTED' | 'REJECTED'
}

export interface VerificationCheck {
  id: string
  category: 'GEOMETRY' | 'ASSEMBLY' | 'PHYSICAL' | 'CAE' | 'MANUFACTURING'
  name: string
  status: VerificationStatus
  measured?: string
  unit?: string
  tolerance?: string
  method: string
  evidenceRefs: string[]
  limitations: string[]
}

export interface Revision {
  id: string
  label: string
  lifecycle: RevisionLifecycle
  author: string
  timestamp: string
  summary: string
  changedComponents: string[]
  commandBatch: string
  verification: VerificationStatus
  parent: string
}

export interface ToolEntry {
  id: string
  name: string
  group: string
  version: string
  riskTier: 0 | 1 | 2 | 3
  scope: 'READ' | 'WRITE'
  status: 'REGISTERED' | 'DISABLED'
  owner: string
}

export interface AuditEntry {
  id: string
  at: string
  actor: string
  action: string
  detail: string
  simulationOnly: boolean
}

export interface BackendInfo {
  mode: string
  apiBase: string
  timestamp: string
  fusionAdapter: string
  liveFusion: boolean
  fusionVersion?: string | null
  fusionDocument?: string | null
}

export interface AppStatePayload {
  projects: Project[]
  resources: Record<string, ProjectResource[]>
  assembly: Record<string, AssemblyNode[]>
  agent: Record<string, AgentState>
  options: Record<string, DesignOption[]>
  checks: Record<string, VerificationCheck[]>
  revisions: Record<string, Revision[]>
  tools: ToolEntry[]
  audit: AuditEntry[]
  autonomyMode: AutonomyMode
  backend: BackendInfo
}

export interface RunSummary {
  id: string
  status: string
  message: string
  createdAt: string
  updatedAt: string
  planId: string | null
  approvalState: string | null
  operationCount: number
  functionCalls: { total: number; ok: number }
}

export interface TraceFunctionCall {
  id: string
  commandId: string
  operation: string
  ok: boolean
  at: string
  request: Record<string, unknown>
  response: Record<string, unknown>
}

export interface RunTrace {
  run: { id: string; project_id: string; status: string; message: string; created_at: string; updated_at: string }
  events: { state: string; message: string; at: string }[]
  messages: { role: string; text: string; kind: string; at: string }[]
  plan: {
    id: string; goal: string; requirements: RequirementRecord[]; operations: PlanOperationRecord[]
    assumptions: string[]; verificationSteps: string[]; planHash: string; batchHash: string
    approvalState: string; riskTier: number
  } | null
  functionCalls: TraceFunctionCall[]
  audit: { action: string; detail: string; at: string; actor: string }[]
}

export interface RequirementRecord {
  id?: string
  type: string
  value: number | string
  unit?: string | null
}

export interface PlanOperationRecord {
  id: string
  name: string
  version?: string
  parameters?: Record<string, unknown>
}


export interface LiveModelStats {
  connected: boolean
  document?: string | null
  fusionVersion?: string | null
  bodies?: number | null
  sketches?: number | null
  extrudes?: number | null
  parameters?: number | null
  bodyNames?: string[]
  sketchNames?: string[]
  featureNames?: string[]
  parameterRows?: ParameterRow[]
}

export interface LiveModelStatsWithNames extends LiveModelStats {
  bodyNames?: string[]
  sketchNames?: string[]
  featureNames?: string[]
}

export interface ConversationMessage {
  id: string
  runId: string
  role: 'user' | 'agent' | 'system'
  text: string
  kind?: string
  at: string
}

export interface EngineeringRecord {
  id: string
  projectId: string
  category: string
  title: string
  detail: string
  refs: string[]
  source: string
  provenance: string
  demo: boolean
  modelScope?: string | null
  createdAt: string
  updatedAt: string
}

export interface EngineeringContextIdentity {
  id: string
  projectId: string
  schemaVersion: string
  contextVersion: number
  createdAt: string
  updatedAt: string
  lastSyncedAt?: string | null
}

export interface EngineeringContextPayload {
  context: EngineeringContextIdentity
  records: EngineeringRecord[]
  categories: string[]
  labels: Record<string, string>
}

export interface ParameterRow {
  name: string
  value: number | null
  unit?: string | null
  expression?: string
  scope?: string
  source?: string
  demo?: boolean
}

export interface OperationRecord {
  id: string
  runId: string | null
  commandId: string
  operation: string
  userRequest: string | null
  planGoal: string | null
  approvalState: string | null
  parameters: Record<string, unknown>
  targets: unknown[]
  status: string
  receiptStatus: string | null
  errors: string[]
  result?: unknown
  snippet?: string | null
  revisionAfter?: string | null
  at: string
}

export interface ChatSession {
  id: string
  projectId: string
  engineeringContextId: string
  title: string
  activeModelId?: string | null
  pinned?: boolean
  createdAt: string
  updatedAt: string
  lastActivityAt?: string
  runCount?: number
}

export interface ParameterRecord {
  id: string
  projectId: string
  modelId: string | null
  revisionId: string | null
  parameterType: 'user' | 'model' | 'sketch' | 'feature'
  nativeType: string | null
  name: string
  expression: string | null
  evaluatedValue: number | null
  unit: string | null
  rawValue: number | null
  rawUnit: string | null
  componentId: string | null
  componentPath: string | null
  featureId: string | null
  nativeId?: string | null
  dependencies: string[]
  dependents: string[]
  source: string
  capability: 'READ_WRITE' | 'READ_ONLY' | 'UNSUPPORTED'
  origin: 'LIVE_FUSION' | 'DEMO' | 'ENGINEER' | 'AGENT' | 'ANALYSIS'
  editable: boolean
  favorite: boolean
  comment: string | null
  syncStatus: string
  lastSyncedAt: string | null
  updatedAt: string
}

export interface ParameterListing {
  total: number
  page: number
  pageSize: number
  items: ParameterRecord[]
  groups: Record<string, ParameterRecord[]> | null
  connection?: 'CONNECTED' | 'DISCONNECTED'
  facets: {
    types: Record<string, number>
    components: string[]
    units: string[]
    externalChanges: number
  }
}

export interface ParameterHistoryEntry {
  id: string
  previousExpression: string | null
  newExpression: string | null
  previousValue: number | null
  newValue: number | null
  changedBy: string
  executionId: string | null
  verification: string | null
  at: string
}

export interface ParameterDetail extends ParameterRecord {
  linkedRequirements: { id: string; title: string; category: string; detail: string; status: string }[]
  linksPersisted?: number
  dependencyEdges?: { from: string; to: string; level: number; source: string; resolved: boolean; direction: string; toComponent?: string; toType?: string }[]
  dependencySource?: string
  history: ParameterHistoryEntry[]
}

export interface CalculatedMetric {
  id: string
  name: string
  value: number | number[] | null
  unit: string | null
  status: string
  source: string
  revisionId?: string | null
  scope?: string | null
  provenance?: string | null
  at: string
}

export interface ConstraintFinding {
  parameter: string
  proposedValue: number
  unit: string
  parameterId: string | null
  dependencies: string[]
  dependents: string[]
  feature: string | null
  componentPath: string | null
  linkedRequirements: string[]
  violations: { requirementId: string; kind: string; bound: number; unit: string; text: string }[]
  status: 'VIOLATION' | 'CHECKED' | 'NO_LINKED_REQUIREMENT'
}

export interface ImpactReport {
  analysisId: string
  requestedChange: { name: string; value: number; unit: string }[]
  graphRevision?: string
  targetResolution: { name: string; resolved: boolean; nodeId?: string; identity?: string; reason?: string; origin?: string }[]
  summary: Record<string, number>
  propagation?: {
    reached: Record<string, unknown[]>
    paths: { from: string; to: string; relation: string; verification: string; source?: string; crossComponent?: boolean; depth: number }[]
    cycles: string[][]
    unsupportedEdges: unknown[]
  }
  requirementEvaluation: { blocked: boolean; findings: (ConstraintFinding & { evaluationStatus?: string; structuralAnalysis?: { status: string; reason: string } })[]; disclaimer: string }
  simulation?: { mode: string; isolatedCopy: { status: string; reason: string }; measuredBefore?: unknown; disclaimer: string }
  requiredRevalidation?: string[]
  unknownImpacts?: Record<string, unknown>
  recommendedActions?: string[]
}

export interface SessionMessagesPayload {
  session: ChatSession
  messages: ConversationMessage[]
  plan: DesignPlan | null
}
