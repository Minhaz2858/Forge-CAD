import '@testing-library/jest-dom/vitest'
import { vi } from 'vitest'

// jsdom does not implement scrolling; the agent panel calls it on new messages.
Element.prototype.scrollIntoView = vi.fn()
