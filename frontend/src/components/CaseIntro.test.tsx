import {render, screen} from '@testing-library/react'
import {MemoryRouter} from 'react-router-dom'
import {describe, expect, it, vi} from 'vitest'
import {CaseIntro, factsLine} from './CaseIntro'
import type {CaseIntroduction} from '../types'

vi.mock('@primer/react', async () => {
  const React = await import('react')
  return {
    Link: ({children, muted: _muted, ...props}: Record<string, unknown>) =>
      React.createElement('a', props, children as React.ReactNode),
  }
})

const written: CaseIntroduction = {
  question: 'When should authentication survive a redirect?',
  heading: 'When should authentication survive a redirect?',
  situation: 'A request carrying an Authorization header is redirected to another URL.',
  area: 'HTTP redirects',
  background: 'Python and basic HTTP authentication.',
  language: 'Python',
  file_count: 1,
  changed_lines: 25,
  project: 'psf/requests',
  version_context: 'Requests 2.20.0',
  original_title: 'Strip Authorization whenever the root URI changes',
}

const fallback: CaseIntroduction = {
  ...written,
  question: null,
  heading: 'Bound EventBroadcaster writes with a worker queue',
  background: null,
  file_count: 2,
  changed_lines: 1,
  original_title: 'Bound EventBroadcaster writes with a worker queue',
}

describe('the shared case introduction', () => {
  it('states language, area, files and changed lines in one line', () => {
    expect(factsLine(written)).toBe('Python · HTTP redirects · One file · 25 changed lines')
    expect(factsLine(fallback)).toBe('Python · HTTP redirects · 2 files · 1 changed line')
  })

  it('leads with the question and keeps the project and original title reachable', () => {
    render(
      <MemoryRouter>
        <CaseIntro introduction={written} level="h2" to="/items/django-message-header-parser" />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', {level: 2})).toHaveTextContent(written.question!)
    expect(screen.getByRole('link', {name: written.question!})).toHaveAttribute('href', '/items/django-message-header-parser')
    expect(screen.getByText('psf/requests · Requests 2.20.0')).toBeInTheDocument()
    expect(screen.getByText('Useful background: Python and basic HTTP authentication.')).toBeInTheDocument()
    expect(screen.getByText(`Original title: ${written.original_title}`)).toBeInTheDocument()
  })

  it('omits what a case has no reliable copy for', () => {
    render(
      <MemoryRouter>
        <CaseIntro introduction={fallback} level="h3" />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', {level: 3})).toHaveTextContent(fallback.heading)
    expect(screen.queryByText(/Useful background/)).toBeNull()
    expect(screen.queryByText(/Original title/)).toBeNull()
  })
})
