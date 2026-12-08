import { useEffect, useRef, useState, type PointerEvent } from 'react'
import {
  Crosshair, Maximize2, MousePointer2, Move, RotateCw, Ruler, Scissors,
} from 'lucide-react'
import { api } from '../../api/client'
import { useApp } from '../../state/AppContext'
import type { AssemblyNode, LiveModelStats } from '../../types'
import { EmptyState } from '../ui'

const tools = [
  { id: 'fit', label: 'Fit', icon: Maximize2 },
  { id: 'orbit', label: 'Orbit', icon: RotateCw },
  { id: 'section', label: 'Section', icon: Scissors },
  { id: 'explode', label: 'Explode', icon: Move },
  { id: 'measure', label: 'Measure', icon: Ruler },
  { id: 'select', label: 'Select', icon: MousePointer2 },
] as const

type ToolId = (typeof tools)[number]['id']

function flatten(nodes: AssemblyNode[]): AssemblyNode[] {
  return nodes.flatMap((node) => [node, ...(node.children ? flatten(node.children) : [])])
}

export function DemoViewport() {
  const { agent, assembly, selectedNodeId, selectNode, backendConnected, backendInfo } = useApp()
  const [activeTool, setActiveTool] = useState<ToolId>('select')
  const [rotation, setRotation] = useState(0)
  const [zoom, setZoom] = useState(1)
  const [section, setSection] = useState(false)
  const [exploded, setExploded] = useState(false)
  const [measure, setMeasure] = useState(false)
  const dragStart = useRef<number | null>(null)

  const demoMode = !backendConnected
  const fusionLive = backendConnected && backendInfo?.liveFusion === true
  const [liveModel, setLiveModel] = useState<LiveModelStats | null>(null)
  const [delta, setDelta] = useState<{ bodies: number; sketches: number; extrudes: number } | null>(null)

  useEffect(() => {
    if (!fusionLive) { setLiveModel(null); setDelta(null); return }
    api.fusionLiveModel()
      .then((payload) => {
        if (!payload.connected) return
        setLiveModel(payload)
        setDelta((previous) => (previous
          ? {
              bodies: payload.bodies != null ? payload.bodies - previous.bodies : 0,
              sketches: payload.sketches != null ? payload.sketches - previous.sketches : 0,
              extrudes: payload.extrudes != null ? payload.extrudes - previous.extrudes : 0,
            }
          : null))
      })
      .catch(() => setLiveModel(null))
  }, [fusionLive, agent.runState, agent.revision])

  const nodes = flatten(assembly)
  const baseId = nodes.find((node) => node.entityType === 'BODY')?.id ?? null
  const ribId = nodes.find((node) => node.entityType === 'FEATURE')?.id ?? null
  const hasDocument = agent.activeDocument !== 'None'

  const runTool = (id: ToolId) => {
    if (id === 'fit') {
      setRotation(0)
      setZoom(1)
      setSection(false)
      setExploded(false)
      setMeasure(false)
      setActiveTool('select')
      return
    }
    setActiveTool(id)
    if (id === 'section') setSection((value) => !value)
    if (id === 'explode') setExploded((value) => !value)
    if (id === 'measure') setMeasure((value) => !value)
  }

  const onPointerDown = (event: PointerEvent<SVGSVGElement>) => {
    if (activeTool !== 'orbit') return
    dragStart.current = event.clientX
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  const onPointerMove = (event: PointerEvent<SVGSVGElement>) => {
    if (dragStart.current === null) return
    const delta = event.clientX - dragStart.current
    setRotation((value) => value + delta * 0.45)
    dragStart.current = event.clientX
  }

  const onPointerUp = () => {
    dragStart.current = null
  }

  const selectPart = (id: string | null) => {
    if (activeTool === 'select' && id) selectNode(id)
  }

  return (
    <section className="viewport" aria-label="3D viewport">
      {demoMode && (
        <div className="viewport-toolbar">
          {tools.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={`viewport-tool ${activeTool === id && id !== 'fit' ? 'is-active' : ''} ${
                (id === 'section' && section) || (id === 'explode' && exploded) || (id === 'measure' && measure) ? 'is-on' : ''
              }`}
              onClick={() => runTool(id)}
              title={label}
            >
              <Icon size={15} /> <span>{label}</span>
            </button>
          ))}
        </div>
      )}

      <div className="viewport-labels">
        {demoMode ? (
          <>
            <span className="geometry-source">DEMO GEOMETRY</span>
            <span className="viewport-source-note">Offline preview · backend not connected</span>
          </>
        ) : fusionLive ? (
          <>
            <span className="geometry-source live">FUSION LIVE</span>
            <span className="viewport-source-note">{liveModel?.document ?? agent.activeDocument}</span>
          </>
        ) : (
          <>
            <span className="geometry-source neutral">NO GEOMETRY SOURCE</span>
            <span className="viewport-source-note">Run the FusionMCP add-in inside Fusion 360 to connect a live session</span>
          </>
        )}
      </div>

      {!demoMode && fusionLive && liveModel && (
        <div className="live-model-card">
          <div className="live-model-title">Live model · {liveModel.document}</div>
          <div className="live-model-stats">
            <div><strong>{liveModel.bodies ?? '—'}</strong><span>bodies</span></div>
            <div><strong>{liveModel.sketches ?? '—'}</strong><span>sketches</span></div>
            <div><strong>{liveModel.extrudes ?? '—'}</strong><span>features</span></div>
            <div><strong>{liveModel.parameters ?? '—'}</strong><span>params</span></div>
          </div>
          {delta && (delta.bodies || delta.sketches || delta.extrudes) ? (
            <div className="live-model-delta">
              {delta.bodies ? `+${delta.bodies} body` : ''}{delta.sketches ? ` · +${delta.sketches} sketch` : ''}{delta.extrudes ? ` · +${delta.extrudes} feature` : ''} since last refresh
            </div>
          ) : null}
        </div>
      )}

      {demoMode && hasDocument ? (
        <svg
          className={`viewport-svg ${activeTool === 'orbit' ? 'is-orbit' : ''}`}
          viewBox="0 0 800 520"
          role="img"
          aria-label="Stylized isometric demo geometry of a mounting bracket"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          <defs>
            <pattern id="demo-grid" width="40" height="40" patternUnits="userSpaceOnUse">
              <path d="M 40 0 L 0 0 0 40" fill="none" stroke="#1c1c20" strokeWidth="1" />
            </pattern>
            <linearGradient id="plate-top" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#46536b" />
              <stop offset="100%" stopColor="#2b3342" />
            </linearGradient>
            <clipPath id="section-clip">
              <rect x="0" y="0" width={section ? 390 : 800} height="520" />
            </clipPath>
          </defs>

          <rect width="800" height="520" fill="url(#demo-grid)" opacity="0.55" />

          <g clipPath="url(#section-clip)">
            <g
              className="geometry-group"
              style={{
                transform: `rotate(${rotation}deg) scale(${zoom})`,
                transformOrigin: '400px 270px',
              }}
            >
              <g
                className={`demo-part ${selectedNodeId === baseId ? 'is-selected' : ''}`}
                onClick={() => selectPart(baseId)}
              >
                <polygon points="150,250 410,170 650,255 390,345" fill="url(#plate-top)" stroke="#6b7c92" strokeWidth="1.5" />
                <polygon points="150,250 390,345 390,375 150,280" fill="#171c26" stroke="#3f3f46" strokeWidth="1.5" />
                <polygon points="390,345 650,255 650,285 390,375" fill="#1f2735" stroke="#3f3f46" strokeWidth="1.5" />
                {[
                  [275, 252], [365, 222], [455, 292], [545, 262],
                ].map(([cx, cy], index) => (
                  <g key={index} onClick={() => selectPart(baseId)}>
                    <ellipse cx={cx} cy={cy} rx="15" ry="8" fill="#0a0a0b" stroke="#6b7c92" strokeWidth="1.5" />
                    <ellipse cx={cx} cy={cy - 1} rx="8" ry="4" fill="#46536b" opacity="0.7" />
                  </g>
                ))}
              </g>

              <g
                className={`demo-part rib ${selectedNodeId === ribId ? 'is-selected' : ''}`}
                style={{ transform: exploded ? 'translate(-28px, -32px)' : undefined }}
                onClick={() => selectPart(ribId)}
              >
                <polygon points="230,240 300,218 340,285 270,307" fill="#4a5b7d" stroke="#7c8ecf" strokeWidth="1.5" />
                <polygon points="230,240 270,307 270,330 230,263" fill="#2a3140" stroke="#5b6a9a" strokeWidth="1" />
              </g>
              <g
                className="demo-part rib"
                style={{ transform: exploded ? 'translate(30px, -26px)' : undefined }}
                onClick={() => selectPart(ribId)}
              >
                <polygon points="455,290 525,268 565,318 495,340" fill="#4a5b7d" stroke="#7c8ecf" strokeWidth="1.5" />
                <polygon points="455,290 495,340 495,363 455,313" fill="#2a3140" stroke="#5b6a9a" strokeWidth="1" />
              </g>

              {measure && (
                <g className="measure-layer">
                  <line x1="150" y1="410" x2="650" y2="410" stroke="#f59e0b" strokeWidth="1.5" />
                  <line x1="150" y1="400" x2="150" y2="420" stroke="#f59e0b" strokeWidth="1.5" />
                  <line x1="650" y1="400" x2="650" y2="420" stroke="#f59e0b" strokeWidth="1.5" />
                  <text x="400" y="402" textAnchor="middle" fill="#f59e0b" fontSize="15">250.0 mm · DEMO</text>
                  <line x1="690" y1="255" x2="690" y2="345" stroke="#f59e0b" strokeWidth="1.5" />
                  <text x="700" y="306" fill="#f59e0b" fontSize="13">120.0 mm · DEMO</text>
                </g>
              )}
            </g>
          </g>

          <g className="axis-indicator" transform="translate(54,458)">
            <line x1="0" y1="0" x2="34" y2="0" stroke="#f43f5e" strokeWidth="2" />
            <line x1="0" y1="0" x2="0" y2="-34" stroke="#10b981" strokeWidth="2" />
            <line x1="0" y1="0" x2="-24" y2="18" stroke="#5e6ad2" strokeWidth="2" />
            <text x="38" y="4" fill="#f43f5e" fontSize="11">X</text>
            <text x="-4" y="-40" fill="#10b981" fontSize="11">Y</text>
            <text x="-38" y="30" fill="#5e6ad2" fontSize="11">Z</text>
          </g>
        </svg>
      ) : (
        <div className="viewport-empty">
          <EmptyState
            title={demoMode ? 'No active document' : fusionLive ? 'Connected to Fusion' : 'No geometry source'}
            description={demoMode
              ? 'This project has no CAD context. Connect Fusion Desktop and open a supported document to inspect geometry.'
              : fusionLive
                ? 'Geometry executes directly in your Fusion session. The stats above mirror your live model; full 3D visualization here comes later.'
                : 'Forge CAD does not display fabricated geometry. Run the FusionMCP add-in inside Fusion 360 to connect a live session, or work offline in demo mode.'}
          />
        </div>
      )}

      <div className="viewport-bottom">
        {demoMode ? (
          <>
            <span className="viewport-mode">
              <Crosshair size={13} /> {activeTool === 'orbit' ? 'Orbit: drag to rotate' : 'Select: click a part to set an entity reference'}
            </span>
            <span className="viewport-warning">
              {section ? 'Section view (demo) · ' : ''}
              {exploded ? 'Exploded view (demo) · ' : ''}
              {measure ? 'Measure overlay is illustrative · ' : ''}
              No geometry inspection was run.
            </span>
          </>
        ) : fusionLive ? (
          <span className="viewport-mode">
            <Crosshair size={13} /> Stats mirror your live Fusion model · refresh after every executed plan
          </span>
        ) : (
          <span className="viewport-warning">
            Viewport controls become active once a live Fusion geometry source is connected.
          </span>
        )}
      </div>
    </section>
  )
}
