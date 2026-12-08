import type { ReactNode } from 'react'
import { AlertTriangle, X } from 'lucide-react'

export type StatusTone = 'good' | 'danger' | 'warning' | 'neutral' | 'info' | 'muted'

export function statusTone(status: string): StatusTone {
  const value = status.toUpperCase()
  if (['PASSED', 'INDEXED', 'COMPLETED', 'ACCEPTED', 'CONNECTED', 'APPROVED', 'REGISTERED', 'ACTIVE', 'AVAILABLE'].includes(value)) return 'good'
  if (['FAILED', 'ERROR', 'REJECTED', 'DISCONNECTED', 'BLOCKED', 'NOT_INSTALLED', 'EXECUTION_FAILED', 'INVALIDATED'].includes(value)) return 'danger'
  if (['WARNING', 'PROCESSING', 'PENDING_REVIEW', 'AWAITING_APPROVAL', 'BUSY', 'EXECUTING', 'CLARIFICATION_REQUIRED', 'REVIEW_REQUIRED', 'PLANNING', 'UNDERSTANDING', 'INSPECTING_CONTEXT', 'RETRIEVING_EVIDENCE', 'PLAN_VALIDATION', 'RECEIVED', 'APPROVED_PENDING'].includes(value)) return 'warning'
  if (['NOT_RUN', 'NOT_SUPPORTED', 'INCONCLUSIVE', 'WORKING', 'UPLOADED', 'DISABLED', 'READ_ONLY', 'CANCELLED'].includes(value)) return 'neutral'
  if (['NO_ACTIVE_DOCUMENT', 'DOCUMENT_UNSUPPORTED', 'FUSION_NOT_RUNNING', 'STARTING', 'AUTHENTICATING', 'INSTALLED', 'SUPERSEDED', 'RESTORED', 'VERIFYING'].includes(value)) return 'info'
  return 'muted'
}

export function StatusBadge({ status, compact = false }: { status: string; compact?: boolean }) {
  return (
    <span className={`status-badge tone-${statusTone(status)} ${compact ? 'is-compact' : ''}`}>
      <span className="status-badge-dot" />
      {status.replaceAll('_', ' ')}
    </span>
  )
}

export function ProvenanceBadge({ value }: { value: 'MEASURED' | 'ESTIMATE' | 'NOT_ASSESSED' }) {
  return <span className={`provenance-badge provenance-${value.toLowerCase()}`}>{value.replace('_', ' ')}</span>
}

export function PageHeader({
  eyebrow, title, description, actions,
}: {
  eyebrow: string
  title: string
  description: string
  actions?: ReactNode
}) {
  return (
    <div className="page-header">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  )
}

export function EmptyState({
  title, description, action, icon,
}: {
  title: string
  description: string
  action?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div className="empty-state">
      <div className="empty-state-icon">{icon ?? <AlertTriangle size={22} />}</div>
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  )
}

export function Modal({
  title, description, children, onClose, footer, wide = false,
}: {
  title: string
  description?: string
  children: ReactNode
  onClose: () => void
  footer?: ReactNode
  wide?: boolean
}) {
  return (
    <div className="modal-layer">
      <button type="button" className="modal-scrim" aria-label="Close dialog" onClick={onClose} />
      <div className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-header">
          <div>
            <h2>{title}</h2>
            {description && <p>{description}</p>}
          </div>
          <button type="button" className="icon-button" aria-label="Close dialog" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-footer">{footer}</div>}
      </div>
    </div>
  )
}
