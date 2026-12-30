import {render, screen} from '@testing-library/react'
import {MemoryRouter} from 'react-router-dom'
import {describe, expect, it, vi} from 'vitest'
import {CallRow} from '../ActivityRow'
import {JourneyEntry} from './JourneyEntry'
import {CaseRow} from '../../screens/JourneyScreen'
import type {CallEntry, JourneyStep, JourneySummary} from '../../types'

vi.mock('@primer/react', () => import('../../test/primerMock'))

const TITLE = 'Add `Content-Length` header for empty bytestream'
const SHOWN = 'Add Content-Length header for empty bytestream'

const STEP: JourneyStep = {key: 'httpx-866', position: 1, title: TITLE, topic: 'Empty body', url: '/cases/httpx-866', state: 'next'}

const SUMMARY: JourneySummary = {
  key: 'what-a-request-sends',
  title: 'What a request sends',
  page_title: 'What a request sends · CodeCourt',
  language: 'Python',
  language_page: null,
  introduction: '',
  service: null,
  destination: 'Say what the server receives.',
  url: '/journeys/what-a-request-sends',
  progress: {total: 1, completed: 0, finished: false, streak: 0, next: STEP, steps: [STEP]},
}

const ENTRY: CallEntry = {
  kind: 'call',
  id: '1',
  title: TITLE,
  journey: 'What a request sends',
  direction: 'Send `Content-Length: 0`',
  url: '/cases/httpx-866',
  at: '2026-12-30T10:00:00Z',
}

function codeIn(container: HTMLElement) {
  return [...container.querySelectorAll('code')].map((node) => node.textContent)
}

describe('a pull request title with code in it', () => {
  it('shows the code on the journey page', () => {
    const {container} = render(<CaseRow step={STEP} />, {wrapper: MemoryRouter})
    expect(screen.getByRole('link', {name: SHOWN})).toBeInTheDocument()
    expect(codeIn(container)).toEqual(['Content-Length'])
  })

  it('shows the code under the button that starts a journey, and plain text in the tooltip', () => {
    const {container} = render(<JourneyEntry summary={SUMMARY} emphasis="quiet" others={[]} />, {wrapper: MemoryRouter})
    expect(codeIn(container)).toEqual(['Content-Length'])
    expect(screen.getByTitle(SHOWN)).toBeInTheDocument()
    expect(container.innerHTML).not.toContain('`')
  })

  it('shows the code in History, in the title and in the call', () => {
    const {container} = render(<CallRow entry={ENTRY} />, {wrapper: MemoryRouter})
    expect(codeIn(container)).toEqual(['Content-Length', 'Content-Length: 0'])
    expect(container.innerHTML).not.toContain('`')
  })
})
