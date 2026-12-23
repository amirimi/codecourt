import {fireEvent, render, screen, within} from '@testing-library/react'
import {MemoryRouter} from 'react-router-dom'
import {describe, expect, it, vi} from 'vitest'
import {UnwindPanel, eventDate, unwindSteps} from './UnwindPanel'
import {anAttempt, aProgress, aTrack, aTrackCase, authoredUnwind} from '../journey/journeyFixtures'
import type {JourneyAttempt, JourneyStanding} from '../../types'

vi.mock('@primer/react', () => import('../../test/primerMock'))

function unwind(step: number, attempt: JourneyAttempt = anAttempt(), standing: JourneyStanding = {progress: aProgress(), following: null}) {
  const props = {onStep: vi.fn(), onShowCite: vi.fn()}
  render(
    <MemoryRouter>
      <UnwindPanel
        journey={aTrack()}
        journeyCase={aTrackCase()}
        attempt={attempt}
        {...standing}
        arriving={null}
        step={step}
        {...props}
      />
    </MemoryRouter>,
  )
  return props
}

describe('the Unwind panel', () => {
  it('reads a date the way the page prints it', () => {
    expect(eventDate('2024-05-20')).toBe('20 May 2024')
    expect(eventDate('2025-08-18')).toBe('18 Aug 2025')
  })

  it('opens on the kept call beside what the project did, then counts each event as a step', () => {
    const props = unwind(0)
    expect(unwindSteps(anAttempt())).toBe(3)
    expect(screen.getByRole('heading', {level: 2, name: 'Merged, then reverted'})).toBeInTheDocument()
    expect(screen.getByRole('region', {name: 'Your call'})).toBeInTheDocument()
    expect(screen.queryByRole('article')).toBeNull()
    expect(screen.getByText('1 of 3')).toBeInTheDocument()
    expect(screen.getByRole('button', {name: 'Earlier'})).toBeDisabled()
    fireEvent.click(screen.getByRole('button', {name: 'What happened next'}))
    expect(props.onStep).toHaveBeenCalledWith(1)
  })

  it('shows one dated event per step', () => {
    unwind(1)
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(screen.getByRole('heading', {level: 3, name: 'Reuse enters the default path.'})).toBeInTheDocument()
    expect(document.querySelector('.unwind-when')).toHaveTextContent('20 May 2024')
    expect(screen.queryByRole('img', {name: 'Worth keeping'})).toBeNull()
  })

  it('keeps the next action where the forward button stood on the last step', () => {
    unwind(2)
    const next = screen.getByRole('button', {name: 'Next: case 2'})
    expect(next.closest('.unwind-controls')).not.toBeNull()
    expect(screen.queryByRole('button', {name: 'What happened next'})).toBeNull()
  })

  it('leads from a finished journey to the next one, and links the finished one', () => {
    const progress = {...aProgress(), total: 1, finished: true, next: null}
    unwind(2, anAttempt(), {progress, following: {title: 'Cancel cleanly', destination: 'Say what keeps running.', url: '/cases/shield-keeps-worker'}})
    expect(screen.getByRole('button', {name: 'Next: Cancel cleanly'}).closest('.unwind-controls')).not.toBeNull()
    expect(screen.getByRole('link', {name: 'Journey complete'})).toHaveAttribute('href', '/journeys/requests-credentials')
  })

  it('offers the catalog once every journey is finished', () => {
    unwind(2, anAttempt(), {progress: {...aProgress(), total: 1, finished: true, next: null}, following: null})
    expect(screen.getByRole('button', {name: 'All journeys'})).toBeInTheDocument()
  })

  it('follows every source link with the words it is quoted for', () => {
    unwind(2)
    const links = screen.getAllByRole('link', {name: /^(Issue 6726|February 2025 report)$/})
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      'https://github.com/psf/requests/issues/6726',
      'https://github.com/psf/requests/issues/6726#issuecomment-2630592379',
    ])
    for (const link of links) {
      const quote = link.nextElementSibling
      expect(quote?.tagName).toBe('BLOCKQUOTE')
      expect(quote?.textContent).not.toBe('')
    }
  })

  it('draws an event’s after-call scene with the failing parts marked, and nothing for an event without one', () => {
    unwind(2)
    const figure = screen.getByRole('figure', {name: 'How a request reaches its context'})
    expect(figure.querySelector('[data-part="ctx"]')).toHaveClass('is-warn')
    document.body.innerHTML = ''
    unwind(1)
    expect(screen.queryByRole('figure')).toBeNull()
  })

  it('returns a citation to the code it names', () => {
    const props = unwind(2)
    const story = within(document.querySelector<HTMLElement>('.unwind-story')!)
    fireEvent.click(story.getByRole('button', {name: 'Show line 17 of urllib3'}))
    expect(props.onShowCite).toHaveBeenCalledWith({kind: 'view', view: 'urllib3', line: 17})
  })

  it('ends on the lesson and the next case', () => {
    unwind(2)
    expect(screen.getByRole('img', {name: 'Worth keeping'})).toBeInTheDocument()
    expect(screen.getByText('History checked through 2026-09-21.')).toBeInTheDocument()
  })

  it('shows a case written for CodeCourt as one undated event under what its code does', () => {
    unwind(1, anAttempt({unwind: authoredUnwind()}))
    expect(screen.getByRole('heading', {level: 2, name: 'What this code does'})).toBeInTheDocument()
    expect(document.querySelector('.unwind-when')).toBeNull()
    expect(screen.getByRole('img', {name: 'Worth keeping'})).toBeInTheDocument()
    expect(screen.queryByText(/History checked through/)).toBeNull()
  })
})
