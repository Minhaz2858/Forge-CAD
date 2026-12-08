import { useRef, useState, type PointerEvent } from 'react'
import { ChevronDown, ChevronUp, GripHorizontal, ListFilter } from 'lucide-react'
import { useApp } from '../../state/AppContext'
import type { AssemblyNode } from '../../types'
import { EmptyState, StatusBadge } from '../ui'

const tabs = ['Activity', 'Properties', 'BOM', 'Feature History', 'Parameters', 'Validation'] as const
type Tab = (typeof tabs)[number]

function flatten(nodes: AssemblyNode[]): AssemblyNode[] {
  return nodes.flatMap((node) => [node, ...(node.children ? flatten(node.children) : [])])
}

const demoBom = [
  { item: '10-01', component: 'rear_crossmember_1', qty: 1, revision: 'A02', material: 'Al 6082-T6' },
  { item: '10-02', component: 'rear_crossmember_2', qty: 1, revision: 'A02', material: 'Al 6082-T6' },
  { item: '20-01', component: 'mount_bracket_1', qty: 1, revision: 'C', material: 'Steel S355' },
  { item: '20-02', component: 'mount_bracket_2', qty: 1, revision: 'C', material: 'Steel S355' },
]

export function ContextualPanel() {
  const { agent, assembly, selectedNode, checks, activeProject } = useApp()
  const [tab, setTab] = useState<Tab>('Activity')
  const [collapsed, setCollapsed] = useState(false)
  const [height, setHeight] = useState(220)
  const drag = useRef<{ y: number; height: number } | null>(null)

  const nodes = flatten(assembly)
  const features = nodes.filter((node) => node.entityType === 'FEATURE')
  const parameters = nodes.filter((node) => node.entityType === 'PARAMETER')

  const onHandleDown = (event: PointerEvent<HTMLDivElement>) => {
    drag.current = { y: event.clientY, height }
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  const onHandleMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return
    const delta = drag.current.y - event.clientY
    setHeight(Math.max(120, Math.min(420, drag.current.height + delta)))
  }
  const onHandleUp = () => { drag.current = null }

  return (
    <section
      className={`contextual-panel ${collapsed ? 'is-collapsed' : ''}`}
      style={{ height: collapsed ? 42 : height }}
      aria-label="Contextual panel"
    >
      {!collapsed && (
        <div
          className="resize-handle"
          onPointerDown={onHandleDown}
          onPointerMove={onHandleMove}
          onPointerUp={onHandleUp}
          onPointerCancel={onHandleUp}
          role="separator"
          aria-label="Resize contextual panel"
          aria-orientation="horizontal"
        >
          <GripHorizontal size={14} />
        </div>
      )}

      <div className="contextual-header">
        <div className="contextual-tabs" role="tablist" aria-label="Contextual panel tabs">
          {tabs.map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={tab === item}
              className={tab === item ? 'is-active' : ''}
              onClick={() => { setTab(item); setCollapsed(false) }}
            >
              {item}
            </button>
          ))}
        </div>
        <div className="contextual-actions">
          {!collapsed && <span className="contextual-scope"><ListFilter size={12} /> {activeProject.name}</span>}
          <button
            type="button"
            className="icon-button small"
            aria-label={collapsed ? 'Expand panel' : 'Collapse panel'}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>
        </div>
      </div>

      {!collapsed && (
        <div className="contextual-body">
          {tab === 'Activity' && (
            <div className="activity-list">
              {[...agent.messages].reverse().slice(0, 12).map((message) => (
                <div key={message.id} className="activity-entry">
                  <span className={`activity-kind ${message.role}`} />
                  <span className="activity-time">{message.at}</span>
                  <strong>{message.role === 'user' ? 'Engineer' : message.role === 'agent' ? 'Agent' : 'System'}</strong>
                  <span>{message.text}</span>
                </div>
              ))}
            </div>
          )}

          {tab === 'Properties' && (
            selectedNode ? (
              <div className="property-grid">
                <div><span>Name</span><strong>{selectedNode.name}</strong></div>
                <div><span>Entity type</span><strong>{selectedNode.entityType.replaceAll('_', ' ')}</strong></div>
                <div><span>Occurrence path</span><code>{selectedNode.occurrencePath?.join(' / ') ?? '—'}</code></div>
                <div><span>Entity token</span><code>{selectedNode.token ?? 'Not available'}</code></div>
                <div><span>Units</span><strong>{selectedNode.units ?? '—'}</strong></div>
                <div><span>Captured value</span><strong>{selectedNode.value ?? '—'}</strong></div>
                <div><span>Visibility</span><strong>{selectedNode.visible ? 'Visible' : 'Hidden'}</strong></div>
                <div><span>Source</span><strong>{agent.activeDocument} · {agent.revision}</strong></div>
              </div>
            ) : (
              <EmptyState
                title="Select an entity to inspect properties"
                description="Properties are contextual. No generic parameter cards are shown for all designs."
              />
            )
          )}

          {tab === 'BOM' && (
            <div className="table-scroll">
              <table className="data-table compact-table">
                <thead><tr><th>Item</th><th>Component</th><th>Qty</th><th>Revision</th><th>Material</th></tr></thead>
                <tbody>
                  {demoBom.map((row) => (
                    <tr key={row.item}>
                      <td className="mono">{row.item}</td><td>{row.component}</td><td>{row.qty}</td>
                      <td className="mono">{row.revision}</td><td>{row.material}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="table-note">Demo BOM. Not extracted from a live project resource.</p>
            </div>
          )}

          {tab === 'Feature History' && (
            features.length ? (
              <div className="feature-list">
                {features.map((feature, index) => (
                  <div key={feature.id} className="feature-row">
                    <span className="mono">{String(index + 1).padStart(2, '0')}</span>
                    <strong>{feature.name}</strong>
                    <span className="feature-state">HEALTHY (demo)</span>
                  </div>
                ))}
              </div>
            ) : <EmptyState title="No feature history" description="No features are available in this demo context." />
          )}

          {tab === 'Parameters' && (
            parameters.length ? (
              <div className="property-grid">
                {parameters.map((parameter) => (
                  <div key={parameter.id}>
                    <span>{parameter.name}</span>
                    <strong>{parameter.value ?? '—'} <small>{parameter.units}</small></strong>
                  </div>
                ))}
              </div>
            ) : <EmptyState title="No parameters available" description="Select a component with user parameters to inspect units and values." />
          )}

          {tab === 'Validation' && (
            checks.length ? (
              <div className="validation-list">
                {checks.map((check) => (
                  <div key={check.id} className="validation-row">
                    <span className="validation-category">{check.category}</span>
                    <strong>{check.name}</strong>
                    <StatusBadge status={check.status} compact />
                    <span>{check.measured ? `${check.measured} ${check.unit ?? ''}` : '—'}</span>
                  </div>
                ))}
              </div>
            ) : <EmptyState title="No checks in this project" description="Verification checks appear here after a real run." />
          )}
        </div>
      )}
    </section>
  )
}
