import { describe, expect, it, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import { statusTone } from '../components/ui'

beforeEach(() => {
  window.history.pushState({}, '', '/projects')
})

describe('status vocabulary', () => {
  it('keeps verification statuses distinct and honest', () => {
    expect(statusTone('PASSED')).toBe('good')
    expect(statusTone('FAILED')).toBe('danger')
    expect(statusTone('WARNING')).toBe('warning')
    expect(statusTone('NOT_RUN')).toBe('neutral')
    expect(statusTone('NOT_SUPPORTED')).toBe('neutral')
    expect(statusTone('INCONCLUSIVE')).toBe('neutral')
  })
})

describe('project isolation', () => {
  it('switches project-scoped resources and CAD context', async () => {
    const user = userEvent.setup()
    render(<App />)

    await user.click(await screen.findByRole('button', { name: 'Switch project' }))
    const menu = screen.getByRole('menu')
    await user.click(within(menu).getByRole('menuitem', { name: /Pump Mount Bracket/ }))

    expect(screen.getByLabelText('Switch project')).toHaveTextContent('Pump Mount Bracket')

    await user.click(screen.getByRole('link', { name: 'Project resources' }))
    expect(await screen.findByText('bracket_requirements.md')).toBeInTheDocument()
    expect(screen.queryByText('Subframe_Requirements.pdf')).not.toBeInTheDocument()

    await user.click(screen.getByRole('link', { name: 'CAD workspace' }))
    expect((await screen.findAllByText('PumpMount_Bracket_v03.f3d')).length).toBeGreaterThan(0)
    expect(screen.queryAllByText('EV_Rear_Subframe_v17.f3d')).toHaveLength(0)
  })
})

describe('approval gate', () => {
  it('records a UI-only approval when Ask before edits is active', async () => {
    const user = userEvent.setup()
    window.history.pushState({}, '', '/workspace')
    render(<App />)

    await user.click(await screen.findByRole('button', { name: /Approve plan/ }))
    expect((await screen.findAllByText(/UI-only approval recorded/)).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/No Fusion command was dispatched/).length).toBeGreaterThan(0)
  })

  it('blocks approval in read-only mode', async () => {
    const user = userEvent.setup()
    window.history.pushState({}, '', '/governance')
    render(<App />)

    await user.click(await screen.findByRole('button', { name: /Read-only/ }))
    await user.click(screen.getByRole('link', { name: 'CAD workspace' }))
    await user.click(await screen.findByRole('button', { name: /Approve plan/ }))

    expect((await screen.findAllByText(/Read-only mode blocks writes/)).length).toBeGreaterThan(0)
  })
})
