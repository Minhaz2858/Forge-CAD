import { useEffect, useState, type CSSProperties } from 'react'
import {
  Box, Boxes, ChevronDown, ChevronRight, Eye, EyeOff, Layers,
  Search, SlidersHorizontal, Wrench,
} from 'lucide-react'
import { api } from '../../api/client'
import { useApp } from '../../state/AppContext'
import type { AssemblyNode } from '../../types'
import { EmptyState } from '../ui'

function nodeIcon(type: AssemblyNode['entityType']) {
  if (type === 'COMPONENT_DEFINITION') return <Boxes size={14} />
  if (type === 'OCCURRENCE') return <Box size={14} />
  if (type === 'BODY') return <Layers size={14} />
  if (type === 'FEATURE') return <Wrench size={14} />
  if (type === 'PARAMETER') return <SlidersHorizontal size={14} />
  return <Layers size={14} />
}

function nodeBadge(type: AssemblyNode['entityType']) {
  if (type === 'COMPONENT_DEFINITION') return 'DEF'
  if (type === 'OCCURRENCE') return 'OCC'
  if (type === 'BODY') return 'BODY'
  if (type === 'FEATURE') return 'FEAT'
  if (type === 'PARAMETER') return 'PARAM'
  return ''
}

function TreeNode({
  node, depth, expanded, toggleExpand, selectedId, onSelect, onVisibility,
}: {
  node: AssemblyNode
  depth: number
  expanded: Set<string>
  toggleExpand: (id: string) => void
  selectedId: string | null
  onSelect: (id: string) => void
  onVisibility: (id: string) => void
}) {
  const hasChildren = Boolean(node.children?.length)
  const isOpen = expanded.has(node.id)
  const isSelected = selectedId === node.id

  return (
    <li className="tree-node">
      <div className={`tree-row ${isSelected ? 'is-selected' : ''} ${!node.visible ? 'is-hidden' : ''}`}>
        <button
          type="button"
          className="tree-chevron"
          onClick={() => hasChildren && toggleExpand(node.id)}
          aria-label={isOpen ? 'Collapse' : 'Expand'}
          disabled={!hasChildren}
        >
          {hasChildren ? (isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />) : <span className="tree-spacer" />}
        </button>
        <button type="button" className="tree-main" onClick={() => onSelect(node.id)} title={node.occurrencePath?.join(' / ') ?? node.name}>
          <span className="tree-icon">{nodeIcon(node.entityType)}</span>
          <span className="tree-name">{node.name}</span>
          <span className={`tree-badge badge-${node.entityType.toLowerCase()}`}>{nodeBadge(node.entityType)}</span>
        </button>
        <button
          type="button"
          className="tree-eye"
          onClick={() => onVisibility(node.id)}
          aria-label={node.visible ? `Hide ${node.name}` : `Show ${node.name}`}
          title={node.visible ? 'Hide' : 'Show'}
        >
          {node.visible ? <Eye size={13} /> : <EyeOff size={13} />}
        </button>
      </div>
      {isOpen && hasChildren && (
        <ul className="tree-children" style={{ '--tree-depth': depth } as CSSProperties}>
          {node.children!.map((child) => (
            <TreeNode
              key={child.id}
              node={child}
              depth={depth + 1}
              expanded={expanded}
              toggleExpand={toggleExpand}
              selectedId={selectedId}
              onSelect={onSelect}
              onVisibility={onVisibility}
            />
          ))}
        </ul>
      )}
    </li>
  )
}

export function AssemblyBrowser({ onCollapse }: { collapsed?: boolean; onCollapse?: () => void }) {
  const { assembly, selectedNodeId, selectNode, toggleNodeVisibility, activeProject, backendConnected, backendInfo } = useApp()
  const [query, setQuery] = useState('')
  const [live, setLive] = useState<{ bodyNames: string[]; sketchNames: string[]; featureNames: string[]; document?: string | null } | null>(null)
  const [selectedOutline, setSelectedOutline] = useState<string | null>(null)

  useEffect(() => {
    const fusionLive = backendConnected && backendInfo?.liveFusion === true
    if (!fusionLive) { setLive(null); return }
    api.fusionLiveModel()
      .then((payload) => payload.connected && setLive({
        bodyNames: payload.bodyNames ?? [],
        sketchNames: payload.sketchNames ?? [],
        featureNames: payload.featureNames ?? [],
        document: payload.document ?? null,
      }))
      .catch(() => setLive(null))
  }, [backendConnected, backendInfo?.liveFusion])
  const [expanded, setExpanded] = useState<Set<string>>(
    () => new Set(assembly.map((node) => node.id)),
  )

  const toggleExpand = (id: string) => {
    setExpanded((previous) => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const hasNodes = assembly.length > 0
  const filtered = query.trim()
    ? assembly.map((node) => ({
        ...node,
        children: node.children?.filter((child) =>
          `${child.name} ${child.entityType}`.toLowerCase().includes(query.trim().toLowerCase())),
      }))
    : assembly

  return (
    <aside className="assembly-browser" aria-label="Assembly browser">
      <div className="panel-heading">
        <div>
          <h2>{live ? 'Model outline' : 'Assembly browser'}</h2>
          <p>{live ? `${live.document} · live from Fusion` : activeProject.name}</p>
        </div>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className="demo-mini">{live ? 'LIVE' : hasNodes ? 'LIVE TREE' : 'EMPTY'}</span>
          {onCollapse && (
            <button type="button" className="outline-collapse" onClick={onCollapse} aria-label="Collapse model outline" title="Collapse">
              ▸
            </button>
          )}
        </span>
      </div>

      {!live && (
        <label className="search-field compact">
          <Search size={14} />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search components" aria-label="Search assembly" />
        </label>
      )}

      <div className="tree-scroll">
        {live ? (
          <div className="model-outline">
            <label className="search-field compact">
              <Search size={14} />
              <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Filter entities" aria-label="Filter outline" />
            </label>
            <div className="outline-live-header">Live model · {live.document} <span className="status-dot good" /></div>
            {([
              ['Bodies', live.bodyNames, 'body'],
              ['Sketches', live.sketchNames, 'sketch'],
              ['Extrude features', live.featureNames, 'feature'],
            ] as [string, string[], string][]).map(([title, names, kind]) => {
              const shown = names.filter((name) => name.toLowerCase().includes(query.trim().toLowerCase()))
              if (query.trim() && shown.length === 0) return null
              return (
                <div className="outline-section" key={title}>
                  <div className="outline-title">{title} <span>{shown.length}</span></div>
                  {shown.map((name) => (
                    <button
                      key={`${kind}-${name}`}
                      type="button"
                      className={`outline-item ${selectedOutline === name ? 'is-selected' : ''}`}
                      onClick={() => setSelectedOutline(name)}
                    >
                      <code>{name}</code>
                      <small>{kind}</small>
                    </button>
                  ))}
                </div>
              )
            })}
            {query.trim() &&
              !live.bodyNames.concat(live.sketchNames, live.featureNames).some((name) => name.toLowerCase().includes(query.trim().toLowerCase())) && (
              <p className="outline-empty">No entities match “{query}”.</p>
            )}
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No assembly data"
            description="Assembly streaming from the live Fusion session is coming next. Until then, describe changes in the agent — plans, approvals and execution already work against your Fusion session."
          />
        ) : (
          <ul className="tree-root">
            {filtered.map((node) => (
              <TreeNode
                key={node.id}
                node={node}
                depth={0}
                expanded={expanded}
                toggleExpand={toggleExpand}
                selectedId={selectedNodeId}
                onSelect={selectNode}
                onVisibility={toggleNodeVisibility}
              />
            ))}
          </ul>
        )}
      </div>

    </aside>
  )
}
