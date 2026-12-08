import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, Box, Clock3, Plus, Search, Users } from 'lucide-react'
import { useApp } from '../state/AppContext'
import { EmptyState, Modal, PageHeader, StatusBadge } from '../components/ui'

function initials(name: string) {
  return name.split(' ').map((part) => part[0]).join('').slice(0, 2).toUpperCase()
}

export function ProjectsPage() {
  const { projects, activeProject, setActiveProject, addProject } = useApp()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<'ALL' | 'ACTIVE' | 'ARCHIVED'>('ALL')
  const [createOpen, setCreateOpen] = useState(false)
  const [newName, setNewName] = useState('')
  const [newDomain, setNewDomain] = useState('')

  const visible = useMemo(() => {
    const term = query.trim().toLowerCase()
    return projects.filter((project) => {
      const matchesFilter = filter === 'ALL' || project.status === filter
      const matchesQuery = !term ||
        project.name.toLowerCase().includes(term) ||
        project.domain.toLowerCase().includes(term) ||
        project.owner.toLowerCase().includes(term)
      return matchesFilter && matchesQuery
    })
  }, [projects, query, filter])

  const openProject = (id: string) => {
    setActiveProject(id)
    navigate('/workspace')
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow="Workspace"
        title="Projects"
        description="Give every design effort its own isolated space — requirements, CAD context, plans and approvals stay together and traceable."
        actions={
          <button type="button" className="button primary" onClick={() => setCreateOpen(true)}>
            <Plus size={16} /> New project
          </button>
        }
      />

      <div className="toolbar">
        <label className="search-field">
          <Search size={16} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search projects, domains or owners"
            aria-label="Search projects"
          />
        </label>
        <div className="segmented" role="group" aria-label="Filter projects by status">
          {(['ALL', 'ACTIVE', 'ARCHIVED'] as const).map((value) => (
            <button
              key={value}
              type="button"
              className={filter === value ? 'is-active' : ''}
              onClick={() => setFilter(value)}
            >
              {value}
            </button>
          ))}
        </div>
        <span className="toolbar-count">{visible.length} of {projects.length} projects</span>
      </div>

      {visible.length === 0 ? (
        <EmptyState
          title="No projects match this filter"
          description="Try a different search term or create a new project."
          action={<button type="button" className="button secondary" onClick={() => setCreateOpen(true)}><Plus size={15} /> New project</button>}
        />
      ) : (
        <div className="project-grid">
          {visible.map((project) => (
            <article key={project.id} className={`project-card ${project.id === activeProject.id ? 'is-current' : ''}`}>
              <div className="project-card-top">
                <div className="project-icon"><Box size={20} /></div>
                <div className="project-card-heading">
                  <h2>{project.name}</h2>
                  <span>{project.domain}</span>
                </div>
                {project.id === activeProject.id && <span className="current-chip">Active</span>}
              </div>

              <p className="project-description">{project.description}</p>

              <div className="project-status-row">
                <StatusBadge status={project.fusionState} compact />
                <StatusBadge status={project.status} compact />
                {project.pendingReviews > 0 && (
                  <span className="review-chip"><Clock3 size={12} /> {project.pendingReviews} pending review{project.pendingReviews > 1 ? 's' : ''}</span>
                )}
              </div>

              <div className="project-meta">
                <span><Users size={14} /> {project.collaborators.length + 1} members</span>
                <span>Updated {new Date(project.updatedAt).toLocaleDateString('en-GB', { day: '2-digit', month: 'short' })}</span>
              </div>

              <div className="project-activity">
                <span className="activity-label">Recent activity</span>
                {project.activity.slice(0, 2).map((item) => (
                  <div key={item.id} className="activity-line">
                    <span className={`activity-dot ${item.kind}`} />
                    <span>{item.text}</span>
                    <small>{item.at}</small>
                  </div>
                ))}
              </div>

              <div className="project-card-footer">
                <div className="avatar-stack">
                  {[project.owner, ...project.collaborators.slice(0, 2)].map((person) => (
                    <span key={person} title={person}>{initials(person)}</span>
                  ))}
                </div>
                <div className="project-card-actions">
                  <button type="button" className="text-button" onClick={() => setActiveProject(project.id)}>
                    Set active
                  </button>
                  <button type="button" className="button small" onClick={() => openProject(project.id)}>
                    Open workspace <ArrowRight size={14} />
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {createOpen && (
        <Modal
          title="Create project"
          description="Creates a UI-only project. No server record is written."
          onClose={() => setCreateOpen(false)}
          footer={
            <>
              <button type="button" className="button ghost" onClick={() => setCreateOpen(false)}>Cancel</button>
              <button
                type="button"
                className="button primary"
                disabled={!newName.trim()}
                onClick={() => {
                  addProject(newName.trim(), newDomain.trim())
                  setCreateOpen(false)
                  setNewName('')
                  setNewDomain('')
                }}
              >
                Create demo project
              </button>
            </>
          }
        >
          <div className="form-grid">
            <label className="field">
              <span>Project name</span>
              <input value={newName} onChange={(event) => setNewName(event.target.value)} placeholder="e.g. Gearbox cover study" autoFocus />
            </label>
            <label className="field">
              <span>Domain</span>
              <input value={newDomain} onChange={(event) => setNewDomain(event.target.value)} placeholder="e.g. Automotive / R&D" />
            </label>
            <div className="form-note">
              The new project starts with no resources, no conversation and no CAD context.
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
