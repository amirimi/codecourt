import {fireEvent, render, screen, within} from '@testing-library/react'
import {MemoryRouter} from 'react-router-dom'
import {describe, expect, it, vi} from 'vitest'
import {Unwind, eventDate} from './Unwind'
import {anAttempt, aProgress, aTrack, aTrackCase, authoredUnwind} from './journeyFixtures'
import type {JourneyAttempt} from '../../types'

vi.mock('@primer/react', () => import('../../test/primerMock'))

function unwind(event: number, attempt: JourneyAttempt = anAttempt()) {
  const props = {onEvent: vi.fn(), onShowCite: vi.fn()}
  render(
    <MemoryRouter>
      <Unwind
        journey={aTrack()}
        journeyCase={aTrackCase()}
        attempt={attempt}
        progress={aProgress()}
        arriving={null}
        event={event}
        {...props}
      />
    </MemoryRouter>,
  )
  return props
}

describe('Unwind', () => {
  it('reads a date the way the page prints it', () => {
    expect(eventDate('2024-05-20')).toBe('20 May 2024')
    expect(eventDate('2025-08-18')).toBe('18 Aug 2025')
  })

  it('names the outcome and steps through dated events one at a time', () => {
    const props = unwind(0)
    expect(screen.getByRole('heading', {level: 2, name: 'Merged, then reverted'})).toBeInTheDocument()
    const tabs = within(screen.getByRole('navigation', {name: 'Unwind events'})).getAllByRole('button')
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      '20 May 2024The change ships',
      '29 May 2024A certificate crosses over',
    ])
    expect(tabs[0]).toHaveAttribute('aria-current', 'step')
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(screen.getByRole('heading', {level: 3, name: 'Reuse enters the default path.'})).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', {name: 'What happened next'}))
    expect(props.onEvent).toHaveBeenCalledWith(1)
    fireEvent.click(tabs[1])
    expect(props.onEvent).toHaveBeenCalledWith(1)
    expect(screen.getByRole('button', {name: 'Earlier'})).toBeDisabled()
    expect(screen.queryByRole('img', {name: 'Worth keeping'})).toBeNull()
  })

  it('keeps the next action where the step button stood, above the card, so it never moves on the last event', () => {
    unwind(0)
    expect(screen.getByRole('button', {name: 'What happened next'}).closest('.unwind-controls')).not.toBeNull()
    document.body.innerHTML = ''
    unwind(1)
    const next = screen.getByRole('button', {name: 'Next: case 2'})
    expect(next.closest('.unwind-controls')).not.toBeNull()
    expect(next.compareDocumentPosition(screen.getByRole('article')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('marks each tab with what happened and repeats no date above the event', () => {
    unwind(1)
    const tabs = screen.getByRole('navigation', {name: 'Unwind events'})
    expect(tabs.querySelectorAll('.glyph')).toHaveLength(2)
    expect(document.querySelector('.unwind-when')).toBeNull()
  })

  it('follows every source link with the words it is quoted for', () => {
    unwind(1)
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
    expect(document.querySelectorAll('blockquote')[1]).toHaveTextContent('Once a client certificate has been passed')
  })

  it('draws an event’s after-call scene beside its story, with the failing parts marked', () => {
    unwind(1)
    const figure = screen.getByRole('figure', {name: 'How a request reaches its context'})
    expect(figure).toHaveTextContent('Scene certificate')
    expect(figure.querySelector('[data-part="ctx"]')).toHaveClass('is-warn')
    expect(figure.querySelector('[data-part="ctx-cert"]')).not.toHaveClass('is-hidden')
  })

  it('draws nothing for an event with no scene', () => {
    unwind(0)
    expect(screen.queryByRole('figure')).toBeNull()
  })

  it('returns a citation to the code it names', () => {
    const props = unwind(1)
    const story = within(document.querySelector<HTMLElement>('.unwind-story')!)
    fireEvent.click(story.getByRole('button', {name: 'Show line 17 of urllib3'}))
    expect(props.onShowCite).toHaveBeenCalledWith({kind: 'view', view: 'urllib3', line: 17})
    fireEvent.click(story.getByRole('button', {name: 'Show src/requests/adapters.py:25 in the change'}))
    expect(props.onShowCite).toHaveBeenCalledWith({kind: 'diff', path: 'src/requests/adapters.py', side: 'new', line: 25})
  })

  it('keeps Earlier and What happened next above the card, so they stay put whatever the story holds', () => {
    unwind(0)
    const card = screen.getByRole('article')
    const next = screen.getByRole('button', {name: 'What happened next'})
    const earlier = screen.getByRole('button', {name: 'Earlier'})
    for (const control of [next, earlier]) {
      expect(control.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    }
  })

  it('ends on the lesson and the next case, leaving the echo to the comparison above it', () => {
    unwind(1)
    expect(screen.queryByText('A maintainer drafted a version of this on 29 May 2024, and it never shipped.')).toBeNull()
    expect(screen.getByRole('img', {name: 'Worth keeping'})).toBeInTheDocument()
    expect(screen.getByRole('button', {name: 'Next: case 2'})).toBeInTheDocument()
    expect(screen.queryByRole('button', {name: 'What happened next'})).toBeNull()
    expect(screen.getByText('History checked through 2026-09-21.')).toBeInTheDocument()
  })

  it('shows a case written for LiCode as one undated event under what its code does', () => {
    unwind(0, anAttempt({unwind: authoredUnwind()}))
    expect(screen.getByRole('heading', {level: 2, name: 'What this code does'})).toBeInTheDocument()
    expect(screen.queryByRole('navigation', {name: 'Unwind events'})).toBeNull()
    expect(screen.queryByRole('button', {name: 'Earlier'})).toBeNull()
    expect(screen.getByRole('img', {name: 'Worth keeping'})).toBeInTheDocument()
    expect(screen.queryByText(/History checked through/)).toBeNull()
  })
})
