import type {
  AgentState,
  AssemblyNode,
  AuditEntry,
  DesignOption,
  Project,
  ProjectResource,
  Revision,
  ToolEntry,
  VerificationCheck,
} from '../types'

/**
 * DEMO DATA ONLY.
 * This module exists to exercise the UI. Nothing here is a live Fusion
 * document, execution receipt, verification result or server record.
 */

export const demoProjects: Project[] = [
  {
    id: 'proj_001',
    name: 'EV Rear Subframe',
    domain: 'Automotive / R&D',
    description: 'Rear subframe architecture study with repeated crossmember occurrences.',
    owner: 'M. Chen',
    collaborators: ['A. Patel', 'L. Novak', 'Forge Agent'],
    status: 'ACTIVE',
    fusionState: 'DISCONNECTED',
    pendingReviews: 2,
    updatedAt: '2026-12-04T09:42:00Z',
    activity: [
      { id: 'a1', text: 'Verification report generated for rev_017', at: '09:42', kind: 'info' },
      { id: 'a2', text: 'Plan FCAD-PLN-018 awaiting approval', at: '09:18', kind: 'warning' },
      { id: 'a3', text: 'Resource BOM_rev12.xlsx indexed', at: 'Yesterday', kind: 'success' },
    ],
  },
  {
    id: 'proj_002',
    name: 'Pump Mount Bracket',
    domain: 'Industrial Equipment',
    description: 'Bounded bracket generation fixture for the first text-to-CAD slice.',
    owner: 'S. Rivera',
    collaborators: ['D. Okafor'],
    status: 'ACTIVE',
    fusionState: 'DISCONNECTED',
    pendingReviews: 0,
    updatedAt: '2026-12-03T16:05:00Z',
    activity: [
      { id: 'b1', text: 'Project created', at: '16:05', kind: 'success' },
      { id: 'b2', text: 'Requirements note uploaded', at: '16:02', kind: 'info' },
    ],
  },
  {
    id: 'proj_003',
    name: 'Prototype Enclosure',
    domain: 'Consumer Hardware',
    description: 'Archived feasibility study. Kept to verify project isolation.',
    owner: 'M. Chen',
    collaborators: [],
    status: 'ARCHIVED',
    fusionState: 'NOT_INSTALLED',
    pendingReviews: 0,
    updatedAt: '2026-11-21T11:30:00Z',
    activity: [{ id: 'c1', text: 'Project archived', at: '11:30', kind: 'warning' }],
  },
]

export const demoResources: Record<string, ProjectResource[]> = {
  proj_001: [
    {
      id: 'res_001', projectId: 'proj_001', filename: 'EV_Rear_Subframe_v17.f3d', kind: 'CAD', extension: 'F3D',
      sizeLabel: '48.2 MB', uploader: 'M. Chen', revision: 'A02', status: 'INDEXED', uploadedAt: '2026-12-02T10:12:00Z',
      detail: 'Native structure indexed; geometry remains in Fusion.',
    },
    {
      id: 'res_002', projectId: 'proj_001', filename: 'crossmember_step_step.stp', kind: 'CAD', extension: 'STP',
      sizeLabel: '12.7 MB', uploader: 'A. Patel', revision: 'A01', status: 'INDEXED', uploadedAt: '2026-12-02T10:18:00Z',
      detail: 'Imported body; no native parametric history.',
    },
    {
      id: 'res_003', projectId: 'proj_001', filename: 'Subframe_Requirements.pdf', kind: 'DOCUMENT', extension: 'PDF',
      sizeLabel: '1.4 MB', uploader: 'L. Novak', revision: 'R04', status: 'INDEXED', uploadedAt: '2026-12-02T11:02:00Z',
      detail: '24 pages. Section and page provenance preserved.',
    },
    {
      id: 'res_004', projectId: 'proj_001', filename: 'BOM_rev12.xlsx', kind: 'TABLE', extension: 'XLSX',
      sizeLabel: '312 KB', uploader: 'M. Chen', revision: '12', status: 'INDEXED', uploadedAt: '2026-12-03T09:15:00Z',
      detail: 'Sheet: Assembly_BOM. 86 rows indexed.',
    },
    {
      id: 'res_005', projectId: 'proj_001', filename: 'Interface_Control_Drawing.dwg', kind: 'DRAWING', extension: 'DWG',
      sizeLabel: '2.8 MB', uploader: 'A. Patel', revision: 'C', status: 'PROCESSING', uploadedAt: '2026-12-04T08:40:00Z',
      detail: 'Drawing extraction in progress. Not searchable yet.',
    },
    {
      id: 'res_006', projectId: 'proj_001', filename: 'DV_Test_Report_Q3.pdf', kind: 'DOCUMENT', extension: 'PDF',
      sizeLabel: '3.1 MB', uploader: 'L. Novak', revision: 'Q3', status: 'FAILED', uploadedAt: '2026-12-04T08:55:00Z',
      error: 'Text extraction failed on page 14 (scanned table).',
      detail: 'Original file retained. Retry with OCR parser.',
    },
  ],
  proj_002: [
    {
      id: 'res_201', projectId: 'proj_002', filename: 'bracket_requirements.md', kind: 'DOCUMENT', extension: 'MD',
      sizeLabel: '6 KB', uploader: 'S. Rivera', revision: 'R01', status: 'INDEXED', uploadedAt: '2026-12-03T16:02:00Z',
      detail: 'Requirements and interface constraints.',
    },
    {
      id: 'res_202', projectId: 'proj_002', filename: 'mount_interface.csv', kind: 'TABLE', extension: 'CSV',
      sizeLabel: '14 KB', uploader: 'D. Okafor', revision: 'R01', status: 'INDEXED', uploadedAt: '2026-12-03T16:04:00Z',
      detail: 'Hole pattern coordinates and tolerances.',
    },
  ],
  proj_003: [],
}

export const demoAssembly: Record<string, AssemblyNode[]> = {
  proj_001: [
    {
      id: 'doc_001', name: 'EV_Rear_Subframe_v17.f3d', entityType: 'DOCUMENT', visible: true,
      token: 'doc-ev-rear-subframe', children: [
        {
          id: 'occ_001', name: 'rear_crossmember_1', entityType: 'OCCURRENCE', visible: true,
          occurrencePath: ['root', 'rear_crossmember_1'], token: 'occ-token-001', children: [
            { id: 'body_001', name: 'CrossmemberBody', entityType: 'BODY', visible: true, token: 'body-token-001' },
            { id: 'feat_001', name: 'Extrude1', entityType: 'FEATURE', visible: true },
            { id: 'par_001', name: 'wall_thickness', entityType: 'PARAMETER', visible: true, units: 'mm', value: '4.0 mm' },
          ],
        },
        {
          id: 'occ_002', name: 'rear_crossmember_2', entityType: 'OCCURRENCE', visible: true,
          occurrencePath: ['root', 'rear_crossmember_2'], token: 'occ-token-002', children: [
            { id: 'body_002', name: 'CrossmemberBody', entityType: 'BODY', visible: true, token: 'body-token-001' },
          ],
        },
        {
          id: 'def_001', name: 'MountBracket (definition)', entityType: 'COMPONENT_DEFINITION', visible: true,
          token: 'component-token-014', children: [
            { id: 'body_003', name: 'BracketBody', entityType: 'BODY', visible: true },
            { id: 'feat_002', name: 'HolePattern4', entityType: 'FEATURE', visible: true },
          ],
        },
        {
          id: 'occ_003', name: 'mount_bracket_1', entityType: 'OCCURRENCE', visible: true,
          occurrencePath: ['root', 'front_module', 'mount_bracket_1'], token: 'occ-token-003', children: [
            { id: 'body_004', name: 'BracketBody', entityType: 'BODY', visible: true },
          ],
        },
        {
          id: 'occ_004', name: 'mount_bracket_2', entityType: 'OCCURRENCE', visible: true,
          occurrencePath: ['root', 'front_module', 'mount_bracket_2'], token: 'occ-token-004', children: [
            { id: 'body_005', name: 'BracketBody', entityType: 'BODY', visible: true },
          ],
        },
      ],
    },
  ],
  proj_002: [
    {
      id: 'doc_002', name: 'PumpMount_Bracket_v03.f3d', entityType: 'DOCUMENT', visible: true, children: [
        {
          id: 'occ_201', name: 'bracket_body_1', entityType: 'OCCURRENCE', visible: true,
          occurrencePath: ['root', 'bracket_body_1'], children: [
            { id: 'body_201', name: 'BracketBody', entityType: 'BODY', visible: true },
            { id: 'par_201', name: 'thickness', entityType: 'PARAMETER', visible: true, units: 'mm', value: '8.0 mm' },
          ],
        },
      ],
    },
  ],
  proj_003: [],
}

const demoPlan: AgentState['plan'] = {
  id: 'plan_018',
  goal: 'Create a 250 mm × 120 mm × 8 mm mounting bracket with four 10 mm through holes.',
  target: 'New part document in proj_001 (no existing occurrence targeted)',
  understanding:
    'The request describes a new isolated part. Existing subframe occurrences are protected and are not targets.',
  requirements: [
    'REQ-001 length = 250 mm (mandatory, user)',
    'REQ-002 width = 120 mm (mandatory, user)',
    'REQ-003 thickness = 8 mm (mandatory, user)',
    'REQ-004 hole_count = 4 (mandatory, user)',
    'REQ-005 hole_diameter = 10 mm (mandatory, user)',
    'REQ-006 edge_offset = 20 mm (mandatory, user)',
  ],
  protectedRefs: ['rear_crossmember_1', 'rear_crossmember_2', 'mount_bracket_1'],
  operations: [
    { id: 'cmd_001', operation: 'create_sketch', version: '1.0', target: 'XY plane', parameters: 'rectangle 250 × 120 mm', riskTier: 1 },
    { id: 'cmd_002', operation: 'create_extrusion', version: '1.0', target: 'sketch_001', parameters: 'distance 8 mm, join', riskTier: 2 },
    { id: 'cmd_003', operation: 'create_hole_pattern', version: '1.0', target: 'body_001', parameters: '4 × Ø10 mm, offset 20 mm', riskTier: 2 },
    { id: 'cmd_004', operation: 'create_fillet', version: '1.0', target: 'edge_set_001', parameters: 'radius 3 mm (assumption)', riskTier: 1 },
  ],
  assumptions: ['Fillet radius 3 mm is an assumption and must be confirmed or removed.'],
  verificationSteps: ['Feature health after recompute', 'Body count = 1', 'Bounding box 250 × 120 × 8 mm', 'Hole count = 4'],
  planHash: 'sha256:6f1c…demo',
  batchHash: 'sha256:9a02…demo',
  expectedRevision: 'rev_000 (new document)',
  expiresAt: '2026-12-04T11:00:00Z',
  riskTier: 2,
  approvalState: 'PENDING',
}

export const demoAgentState: Record<string, AgentState> = {
  proj_001: {
    runState: 'AWAITING_APPROVAL',
    activeDocument: 'EV_Rear_Subframe_v17.f3d',
    revision: 'rev_017',
    designType: 'Hybrid design',
    units: 'mm / kg / deg',
    evidence: [
      {
        id: 'ev_001', source: 'Subframe_Requirements.pdf', locator: 'p. 7, §3.2', kind: 'REQUIREMENT', confidence: 'DIRECT',
        quote: 'Mounting interface envelope shall remain unchanged across revisions.',
      },
      {
        id: 'ev_002', source: 'Interface_Control_Drawing.dwg', locator: 'sheet IC-04', kind: 'DRAWING', confidence: 'SUPPORTING',
        quote: 'Four-hole pattern referenced; drawing extraction still processing.',
      },
      {
        id: 'ev_003', source: 'CAD inspection snapshot', locator: 'doc_001 / rev_017', kind: 'CAD', confidence: 'DIRECT',
        quote: 'Crossmember occurrences 1 and 2 share a component definition; edits to the definition affect both.',
      },
    ],
    plan: demoPlan,
    executionProgress: 0,
    verificationSummary: [],
    lastAudit: 'No approval recorded. No command dispatched.',
    messages: [
      { id: 'm0', role: 'system', text: 'DEMO SESSION — no Fusion connection. Plans and progress are simulated in the UI only.', at: '09:10', kind: 'note' },
      { id: 'm1', role: 'user', text: 'Create a 250 mm by 120 mm mounting bracket, 8 mm thick, with four holes.', at: '09:11' },
      { id: 'm2', role: 'agent', text: 'I can plan this as a new isolated part. I need the hole diameter and edge offset before a write plan is valid. I will not touch the existing crossmembers.', at: '09:11', kind: 'clarification' },
      { id: 'm3', role: 'user', text: 'Use 10 mm holes with a 20 mm edge offset.', at: '09:13' },
      { id: 'm4', role: 'agent', text: 'Intent restated: new 250 × 120 × 8 mm bracket, four Ø10 mm through holes at 20 mm edge offset. I found the protected-interface requirement in Subframe_Requirements.pdf §3.2. Review the plan below; the fillet radius is an explicit assumption.', at: '09:14' },
    ],
  },
  proj_002: {
    runState: 'RECEIVED',
    activeDocument: 'PumpMount_Bracket_v03.f3d',
    revision: 'rev_003',
    designType: 'Part design',
    units: 'mm / kg / deg',
    evidence: [],
    plan: null,
    executionProgress: 0,
    verificationSummary: [],
    lastAudit: 'No run recorded.',
    messages: [
      { id: 'm200', role: 'system', text: 'DEMO SESSION — no Fusion connection. Plans and progress are simulated in the UI only.', at: '16:05', kind: 'note' },
    ],
  },
  proj_003: {
    runState: 'CANCELLED', activeDocument: 'None', revision: '—', designType: 'Not available', units: '—',
    evidence: [], plan: null, executionProgress: 0, verificationSummary: [], lastAudit: 'Project archived.',
    messages: [{ id: 'm300', role: 'system', text: 'This project is archived. Select an active project to start a session.', at: '11:30', kind: 'note' }],
  },
}

export const demoOptions: Record<string, DesignOption[]> = {
  proj_001: [
    {
      id: 'opt_a', name: 'Option A — Flat plate + pattern', approach: 'Sketch rectangle, extrude 8 mm, then a four-hole pattern.',
      rationale: 'Fewest operations and easiest to regenerate with named parameters.',
      targetComponents: ['new bracket part'], assumptions: ['Fillet radius 3 mm if approved'],
      risks: ['Pattern may need re-resolution if upstream profile changes'],
      manufacturing: 'Waterjet or CNC from plate stock; no draft required.',
      evidence: 'Subframe_Requirements.pdf p.7 §3.2; mount_interface.csv',
      feasibility: 'Supported operation set', verification: 'Feature health, body count, bounding box, hole count',
      coverage: 86, status: 'AVAILABLE',
      metrics: [
        { id: 'ma1', label: 'Mass', value: '1.88', provenance: 'MEASURED' },
        { id: 'ma2', label: 'Volume', value: '237,000', provenance: 'MEASURED' },
        { id: 'ma3', label: 'Stiffness', value: 'NOT_ASSESSED', provenance: 'NOT_ASSESSED' },
      ],
    },
    {
      id: 'opt_b', name: 'Option B — Ribbed bracket', approach: 'Base plate plus two stiffening ribs integrated before hole pattern.',
      rationale: 'Improves local stiffness at the interface without changing outer envelope.',
      targetComponents: ['new bracket part'], assumptions: ['Rib thickness 4 mm', 'Rib height 18 mm'],
      risks: ['Added topology makes face references less stable', 'More operations to verify'],
      manufacturing: 'CNC from billet or casting; tool access needs review.',
      evidence: 'DV_Test_Report_Q3.pdf (ingestion FAILED — not usable as evidence)',
      feasibility: 'Supported operation set', verification: 'Feature health, interference, bounding box, hole count',
      coverage: 71, status: 'AVAILABLE',
      metrics: [
        { id: 'mb1', label: 'Mass', value: '2.14', provenance: 'ESTIMATE' },
        { id: 'mb2', label: 'Volume', value: '271,000', provenance: 'ESTIMATE' },
        { id: 'mb3', label: 'Stiffness', value: 'NOT_ASSESSED', provenance: 'NOT_ASSESSED' },
      ],
    },
    {
      id: 'opt_c', name: 'Option C — Imported STEP reference', approach: 'Reuse supplier STEP geometry as a starting body.',
      rationale: 'Potentially faster if supplier geometry already matches the interface.',
      targetComponents: ['crossmember_step_step.stp'],
      assumptions: ['Supplier file is current revision'],
      risks: ['No native parametric history', 'Universal editability not supported'],
      manufacturing: 'Depends on supplier process',
      evidence: 'crossmember_step_step.stp (structure only)',
      feasibility: 'Limited — direct modeling only', verification: 'Body validity and bounding box only',
      coverage: 42, status: 'AVAILABLE',
      metrics: [
        { id: 'mc1', label: 'Mass', value: 'NOT_ASSESSED', provenance: 'NOT_ASSESSED' },
        { id: 'mc2', label: 'Volume', value: 'NOT_ASSESSED', provenance: 'NOT_ASSESSED' },
        { id: 'mc3', label: 'Stiffness', value: 'NOT_ASSESSED', provenance: 'NOT_ASSESSED' },
      ],
    },
  ],
  proj_002: [
    {
      id: 'opt_201', name: 'Option A — Patterned plate', approach: 'Extrude 8 mm plate and apply the four-hole pattern from mount_interface.csv.',
      rationale: 'Matches the supplied interface coordinates exactly.',
      targetComponents: ['bracket_body_1'], assumptions: [],
      risks: ['Hole tolerance stack-up not assessed'],
      manufacturing: 'CNC machining', evidence: 'mount_interface.csv R01',
      feasibility: 'Supported operation set', verification: 'Feature health, hole positions, bounding box',
      coverage: 94, status: 'AVAILABLE',
      metrics: [
        { id: 'm201', label: 'Mass', value: '0.62', provenance: 'ESTIMATE' },
        { id: 'm202', label: 'Volume', value: '78,000', provenance: 'ESTIMATE' },
      ],
    },
  ],
  proj_003: [],
}

export const demoChecks: Record<string, VerificationCheck[]> = {
  proj_001: [
    { id: 'v1', category: 'GEOMETRY', name: 'Feature/timeline health', status: 'PASSED', method: 'Fusion Feature.healthState', evidenceRefs: ['receipt_017'], limitations: ['Baseline snapshot only'], measured: '0 unhealthy features' },
    { id: 'v2', category: 'GEOMETRY', name: 'Expected body count', status: 'PASSED', method: 'Fusion component bodies', evidenceRefs: ['receipt_017'], limitations: [], measured: '1', unit: 'count' },
    { id: 'v3', category: 'ASSEMBLY', name: 'Protected interface unchanged', status: 'WARNING', method: 'Baseline/candidate comparison', evidenceRefs: ['rev_016', 'rev_017'], limitations: ['Drawing extraction incomplete'], measured: 'Envelope unchanged; drawing evidence pending' },
    { id: 'v4', category: 'ASSEMBLY', name: 'Interference with mating parts', status: 'NOT_RUN', method: 'WorkingModel interference', evidenceRefs: [], limitations: ['Mating part not loaded in demo'] },
    { id: 'v5', category: 'PHYSICAL', name: 'Mass', status: 'PASSED', method: 'Fusion PhysicalProperties', evidenceRefs: ['receipt_017'], limitations: [], measured: '1.88', unit: 'kg' },
    { id: 'v6', category: 'PHYSICAL', name: 'Bounding box', status: 'PASSED', method: 'Fusion bounding box', evidenceRefs: ['receipt_017'], limitations: [], measured: '250 × 120 × 8', unit: 'mm' },
    { id: 'v7', category: 'CAE', name: 'Static stress', status: 'NOT_SUPPORTED', method: 'No solver connected', evidenceRefs: [], limitations: ['Requires real solver, material, loads, boundary conditions and mesh.'], },
    { id: 'v8', category: 'MANUFACTURING', name: 'Minimum wall thickness rule', status: 'NOT_RUN', method: 'Rule set not configured', evidenceRefs: [], limitations: ['No approved process rule available'] },
  ],
  proj_002: [
    { id: 'v201', category: 'GEOMETRY', name: 'Feature/timeline health', status: 'NOT_RUN', method: 'Fusion Feature.healthState', evidenceRefs: [], limitations: ['No execution receipt in demo'] },
    { id: 'v202', category: 'CAE', name: 'Static stress', status: 'NOT_SUPPORTED', method: 'No solver connected', evidenceRefs: [], limitations: ['CAE is not implied by geometry checks.'] },
  ],
  proj_003: [],
}

export const demoRevisions: Record<string, Revision[]> = {
  proj_001: [
    { id: 'rev_017', label: 'rev_017', lifecycle: 'PENDING_REVIEW', author: 'Forge Agent', timestamp: '2026-12-04T09:32:00Z', summary: 'Hole pattern added to bracket study; baseline comparison attached.', changedComponents: ['mount_bracket_1', 'mount_bracket_2'], commandBatch: 'batch_014', verification: 'WARNING', parent: 'rev_016' },
    { id: 'rev_016', label: 'rev_016', lifecycle: 'ACCEPTED', author: 'M. Chen', timestamp: '2026-12-03T14:10:00Z', summary: 'Crossmember thickness parameter updated to 4 mm.', changedComponents: ['rear_crossmember_1', 'rear_crossmember_2'], commandBatch: 'batch_013', verification: 'PASSED', parent: 'rev_015' },
    { id: 'rev_015', label: 'rev_015', lifecycle: 'SUPERSEDED', author: 'A. Patel', timestamp: '2026-12-02T17:45:00Z', summary: 'Mount bracket occurrences repositioned.', changedComponents: ['mount_bracket_1', 'mount_bracket_2'], commandBatch: 'batch_012', verification: 'PASSED', parent: 'rev_014' },
    { id: 'rev_014', label: 'rev_014', lifecycle: 'ACCEPTED', author: 'L. Novak', timestamp: '2026-12-01T11:20:00Z', summary: 'Initial subframe structure imported.', changedComponents: ['doc_001'], commandBatch: '—', verification: 'NOT_RUN', parent: '—' },
  ],
  proj_002: [
    { id: 'rev_003', label: 'rev_003', lifecycle: 'WORKING', author: 'S. Rivera', timestamp: '2026-12-03T16:00:00Z', summary: 'Initial bracket parameters.', changedComponents: ['bracket_body_1'], commandBatch: '—', verification: 'NOT_RUN', parent: '—' },
  ],
  proj_003: [],
}

export const demoTools: ToolEntry[] = [
  { id: 't1', name: 'get_active_document', group: 'CAD read', version: '1.0', riskTier: 0, scope: 'READ', status: 'REGISTERED', owner: 'Fusion connector' },
  { id: 't2', name: 'get_assembly_tree', group: 'CAD read', version: '1.0', riskTier: 0, scope: 'READ', status: 'REGISTERED', owner: 'Fusion connector' },
  { id: 't3', name: 'get_selected_entities', group: 'CAD read', version: '1.0', riskTier: 0, scope: 'READ', status: 'REGISTERED', owner: 'Fusion connector' },
  { id: 't4', name: 'search_project_resources', group: 'Knowledge', version: '1.1', riskTier: 0, scope: 'READ', status: 'REGISTERED', owner: 'Knowledge service' },
  { id: 't5', name: 'create_sketch', group: 'CAD write', version: '1.0', riskTier: 1, scope: 'WRITE', status: 'REGISTERED', owner: 'Execution engine' },
  { id: 't6', name: 'create_extrusion', group: 'CAD write', version: '1.0', riskTier: 2, scope: 'WRITE', status: 'REGISTERED', owner: 'Execution engine' },
  { id: 't7', name: 'create_hole_pattern', group: 'CAD write', version: '1.0', riskTier: 2, scope: 'WRITE', status: 'REGISTERED', owner: 'Execution engine' },
  { id: 't8', name: 'restore_revision', group: 'Revision', version: '1.0', riskTier: 3, scope: 'WRITE', status: 'DISABLED', owner: 'Revision service' },
]

export const demoAudit: AuditEntry[] = [
  { id: 'aud_001', at: '2026-12-04T09:14:00Z', actor: 'Forge Agent (demo)', action: 'PLAN_CREATED', detail: 'plan_018 · hash sha256:6f1c…demo', simulationOnly: true },
  { id: 'aud_002', at: '2026-12-04T09:18:00Z', actor: 'System (demo)', action: 'APPROVAL_REQUESTED', detail: 'Awaiting engineer approval; no command dispatched', simulationOnly: true },
]

export const allowedVerificationStatuses = [
  'PASSED', 'FAILED', 'WARNING', 'NOT_RUN', 'NOT_SUPPORTED', 'BLOCKED', 'INCONCLUSIVE',
] as const
