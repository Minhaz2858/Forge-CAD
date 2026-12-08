import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, Check, GitCompare, SlidersHorizontal, X } from 'lucide-react'
import { useApp } from '../state/AppContext'
import { EmptyState, PageHeader, ProvenanceBadge, StatusBadge } from '../components/ui'
import type { DesignOption } from '../types'

function OptionPreview({ index }: { index: number }) {
  return (
    <svg className="option-preview" viewBox="0 0 260 140" role="img" aria-label="Illustrative option preview">
      <defs>
        <linearGradient id={`option-grad-${index}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#46536b" />
          <stop offset="100%" stopColor="#2b3342" />
        </linearGradient>
      </defs>
      <polygon points="30,88 130,50 230,88 130,126" fill={`url(#option-grad-${index})`} stroke="#6b7c92" />
      <polygon points="30,88 130,126 130,136 30,98" fill="#171c26" stroke="#3f3f46" />
      <polygon points="130,126 230,88 230,98 130,136" fill="#1f2735" stroke="#3f3f46" />
      {index === 1 && (
        <polygon points="70,82 105,70 130,104 95,116" fill="#4a5b7d" stroke="#7c8ecf" />
      )}
      {index === 2 && (
        <polygon points="150,82 185,70 210,104 175,116" fill="#4a5b7d" stroke="#7c8ecf" />
      )}
      {[[90, 88], [130, 74], [170, 88], [130, 108]].map(([cx, cy], i) => (
        <ellipse key={i} cx={cx} cy={cy} rx="6" ry="3" fill="#0a0a0b" stroke="#6b7c92" />
      ))}
      <text x="130" y="24" textAnchor="middle" fill="#71717a" fontSize="10">ILLUSTRATIVE · NOT CAD</text>
    </svg>
  )
}

export function OptionsPage() {
  const { options, selectedOptionId, selectOption, rejectOption, activeProject, appendAudit } = useApp()
  const navigate = useNavigate()
  const [massWeight, setMassWeight] = useState(50)
  const [stiffnessWeight, setStiffnessWeight] = useState(50)

  const selected = options.find((option) => option.id === selectedOptionId) ?? null

  return (
    <div className="page">
      <PageHeader
        eyebrow={`Project / ${activeProject.name}`}
        title="Design options"
        description="Compare alternatives with measured, estimated and unknown values kept separate — so trade-offs are honest instead of optimistic."
        actions={
          <button type="button" className="button secondary" onClick={() => appendAudit('OPTIONS_REFRESH', 'Demo options unchanged; no planner run')}>
            <GitCompare size={15} /> Generate options
          </button>
        }
      />

      <div className="inline-alert info">
        <SlidersHorizontal size={16} />
        <span>
          Engineer-set weights are required before scoring. Mass {massWeight}% · Stiffness {stiffnessWeight}%.
          Stiffness is <strong>NOT_ASSESSED</strong> in every demo option, so no composite score is shown.
        </span>
        <div className="weight-controls">
          <input type="range" min="0" max="100" value={massWeight} onChange={(event) => setMassWeight(Number(event.target.value))} aria-label="Mass weight" />
          <input type="range" min="0" max="100" value={stiffnessWeight} onChange={(event) => setStiffnessWeight(Number(event.target.value))} aria-label="Stiffness weight" />
        </div>
      </div>

      {selected && (
        <div className="selected-option-banner">
          <Check size={17} />
          <div>
            <strong>{selected.name} selected</strong>
            <span>Selection does not authorize a CAD write. An execution plan must still be created and approved.</span>
          </div>
          <button type="button" className="button primary small" onClick={() => navigate('/workspace')}>
            Open workspace <ArrowRight size={14} />
          </button>
        </div>
      )}

      {options.length === 0 ? (
        <EmptyState title="No options available" description="This project has no demo design options." />
      ) : (
        <div className="option-grid">
          {options.map((option, index) => (
            <OptionCard
              key={option.id}
              option={option}
              index={index}
              isSelected={option.id === selectedOptionId}
              onSelect={() => selectOption(option.id)}
              onReject={() => rejectOption(option.id)}
            />
          ))}
        </div>
      )}

      {options.length > 0 && (
        <section className="panel comparison-panel">
          <div className="panel-heading">
            <div>
              <h2>Side-by-side comparison</h2>
              <p>Unknown values remain NOT_ASSESSED. They are never rendered as zero or passed.</p>
            </div>
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Dimension</th>
                  {options.map((option) => <th key={option.id}>{option.name}</th>)}
                </tr>
              </thead>
              <tbody>
                {['Mass', 'Volume', 'Stiffness'].map((label) => (
                  <tr key={label}>
                    <td><strong>{label}</strong></td>
                    {options.map((option) => {
                      const metric = option.metrics.find((item) => item.label === label)
                      return (
                        <td key={option.id}>
                          {metric ? (
                            <span className="metric-cell">
                              <strong>{metric.value}</strong>
                              <ProvenanceBadge value={metric.provenance} />
                            </span>
                          ) : <span className="row-muted">NOT_ASSESSED</span>}
                        </td>
                      )
                    })}
                  </tr>
                ))}
                <tr>
                  <td><strong>Requirement coverage</strong></td>
                  {options.map((option) => <td key={option.id}>{option.coverage}%</td>)}
                </tr>
                <tr>
                  <td><strong>CAD feasibility</strong></td>
                  {options.map((option) => <td key={option.id}>{option.feasibility}</td>)}
                </tr>
                <tr>
                  <td><strong>Verification status</strong></td>
                  {options.map((option) => <td key={option.id}><StatusBadge status="NOT_RUN" compact /> {option.verification}</td>)}
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}

function OptionCard({
  option, index, isSelected, onSelect, onReject,
}: {
  option: DesignOption
  index: number
  isSelected: boolean
  onSelect: () => void
  onReject: () => void
}) {
  return (
    <article className={`option-card ${isSelected ? 'is-selected' : ''}`}>
      <OptionPreview index={index} />
      <div className="option-card-body">
        <div className="option-title-row">
          <h2>{option.name}</h2>
          <StatusBadge status={option.status} compact />
        </div>
        <p className="option-approach">{option.approach}</p>
        <p className="option-rationale">{option.rationale}</p>

        <div className="option-metrics">
          {option.metrics.map((metric) => (
            <div key={metric.id} className="option-metric">
              <span>{metric.label}</span>
              <strong>{metric.value}</strong>
              <ProvenanceBadge value={metric.provenance} />
            </div>
          ))}
        </div>

        <div className="coverage">
          <div className="coverage-head"><span>Requirement coverage</span><strong>{option.coverage}%</strong></div>
          <div className="coverage-track"><div style={{ width: `${option.coverage}%` }} /></div>
        </div>

        <div className="option-detail"><span>Targets</span>{option.targetComponents.join(', ')}</div>
        <div className="option-detail"><span>Assumptions</span>{option.assumptions.length ? option.assumptions.join(' · ') : 'None'}</div>
        <div className="option-detail warning"><span>Risks</span>{option.risks.length ? option.risks.join(' · ') : 'None listed'}</div>
        <div className="option-detail"><span>Manufacturing</span>{option.manufacturing}</div>
        <div className="option-detail"><span>Evidence</span>{option.evidence}</div>
        <div className="option-detail"><span>Verification plan</span>{option.verification}</div>

        <div className="option-actions">
          <button type="button" className="button primary small" onClick={onSelect} disabled={isSelected}>
            <Check size={14} /> {isSelected ? 'Selected' : 'Select option'}
          </button>
          <button type="button" className="button ghost small" onClick={onReject}><X size={14} /> Reject</button>
          <span className="option-no-execute">No direct execution</span>
        </div>
      </div>
    </article>
  )
}
