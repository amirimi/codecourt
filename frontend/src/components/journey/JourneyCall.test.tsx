import {fireEvent, render, screen} from '@testing-library/react'
import {MemoryRouter} from 'react-router-dom'
import {describe, expect, it, vi} from 'vitest'
import {KeptCall, JourneyCall} from './JourneyCall'
import {anAttempt, aTrackCase} from './journeyFixtures'

vi.mock('@primer/react', () => import('../../test/primerMock'))

function call(overrides: Partial<Parameters<typeof JourneyCall>[0]> = {}) {
  const props = {
    journeyCase: aTrackCase(),
    total: 4,
    chosen: null,
    note: '',
    guest: false,
    submitting: false,
    focusSubmit: false,
    status: '',
    docked: false,
    onChoose: vi.fn(),
    onNote: vi.fn(),
    onSubmit: vi.fn(),
    onReveal: vi.fn(),
    ...overrides,
  }
  render(<JourneyCall {...props} />)
  return props
}

describe('the call under the code', () => {
  it('asks no question in words, so the directions carry the call', () => {
    call()
    expect(screen.getByRole('region', {name: 'Make your call'})).toBeInTheDocument()
    expect(screen.getByRole('group', {name: 'Directions'})).toBeInTheDocument()
    expect(screen.queryByRole('heading')).toBeNull()
    expect(screen.queryByText(/\?/)).toBeNull()
  })

  it('keeps a live button that points to the directions when none is chosen', () => {
    const props = call()
    const keep = screen.getByRole('button', {name: 'Keep my call'})
    expect(keep).toBeEnabled()
    fireEvent.click(keep)
    expect(props.onSubmit).not.toHaveBeenCalled()
    expect(screen.getAllByRole('radio')[0]).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent('Choose a direction first.')
  })

  it('marks each direction with the pictograph of its kind of move and its count as marks', () => {
    call()
    expect(document.querySelectorAll('.journey-direction .glyph')).toHaveLength(4)
    expect(screen.getByRole('list', {name: 'Case 1 of 4'})).toBeInTheDocument()
  })

  it('focuses Keep my call once a restored call is due', () => {
    call({chosen: 'narrow', focusSubmit: true})
    expect(screen.getByRole('button', {name: 'Keep my call'})).toHaveFocus()
  })

  it('keeps the chosen direction when the button is pressed', () => {
    const props = call({chosen: 'narrow'})
    fireEvent.click(screen.getByRole('button', {name: 'Keep my call'}))
    expect(props.onSubmit).toHaveBeenCalled()
  })

  it('shows only labels while docked, each detail as its tooltip, and the note once a direction is chosen', () => {
    call({docked: true, chosen: 'narrow'})
    const section = screen.getByRole('region', {name: 'Make your call'})
    expect(section).toHaveAttribute('data-docked', 'true')
    expect(screen.getByRole('textbox', {name: 'Your condition or concern (optional)'})).toBeInTheDocument()
    expect(screen.getByText('Limit who shares a context').closest('label')).toHaveAttribute('title', 'Reuse it for some callers, not all.')
  })

  it('offers a phone reader a way down to the directions while docked', () => {
    const props = call({docked: true})
    fireEvent.click(screen.getByRole('button', {name: 'Choose a direction'}))
    expect(props.onReveal).toHaveBeenCalled()
  })

  it('drops the way down once a direction is chosen, so Keep my call takes its place', () => {
    call({docked: true, chosen: 'narrow'})
    expect(screen.queryByRole('button', {name: 'Choose a direction'})).toBeNull()
  })

  it('offers four directions, each with its detail, and keeps nothing until one is chosen', () => {
    const props = call()
    const radios = screen.getAllByRole('radio')
    expect(radios).toHaveLength(4)
    expect(screen.getByRole('radio', {name: /Limit who shares a context/})).toHaveAccessibleName(
      'Limit who shares a context Reuse it for some callers, not all.',
    )
    fireEvent.click(screen.getByRole('radio', {name: /Limit who shares a context/}))
    expect(props.onChoose).toHaveBeenCalledWith('narrow')
  })

  it('takes an optional note of up to 280 characters', () => {
    const props = call({chosen: 'narrow'})
    const note = screen.getByRole('textbox', {name: 'Your condition or concern (optional)'})
    expect(note).toHaveAttribute('maxlength', '280')
    fireEvent.change(note, {target: {value: 'Only without certificates'}})
    expect(props.onNote).toHaveBeenCalledWith('Only without certificates')
    expect(screen.getByRole('button', {name: 'Keep my call'})).toBeEnabled()
  })

  it('asks a guest to sign in to keep the call', () => {
    call({guest: true, chosen: 'carry'})
    expect(screen.getByRole('button', {name: 'Sign in to keep my call'})).toBeEnabled()
  })

  it('names no answer as right and shows no hint', () => {
    call()
    expect(screen.queryByText(/hint|correct|right answer/i)).toBeNull()
  })
})

describe('the kept call', () => {
  it('reads back in one line with the note in quotes', () => {
    render(
      <MemoryRouter>
        <KeptCall journeyCase={aTrackCase()} attempt={anAttempt({note: 'Only without certificates'})} />
      </MemoryRouter>,
    )
    const line = screen.getByRole('region', {name: 'Your call'})
    expect(line).toHaveTextContent('Limit who shares a context')
    expect(line).toHaveTextContent('“Only without certificates”')
    expect(screen.getByRole('button', {name: 'Report this case'})).toBeInTheDocument()
  })

  it('leaves the quotes out when there is no note', () => {
    render(
      <MemoryRouter>
        <KeptCall journeyCase={aTrackCase()} attempt={anAttempt({note: null})} />
      </MemoryRouter>,
    )
    expect(screen.getByRole('region', {name: 'Your call'})).not.toHaveTextContent('“')
  })

  it('offers the checks of a case written with checks, and nothing for a historical one', () => {
    const {unmount} = render(
      <MemoryRouter>
        <KeptCall journeyCase={aTrackCase()} attempt={anAttempt({checks_url: '/investigate/tenant-profile-cache'})} />
      </MemoryRouter>,
    )
    expect(screen.getByRole('button', {name: 'Run its checks'})).toBeInTheDocument()
    unmount()
    render(
      <MemoryRouter>
        <KeptCall journeyCase={aTrackCase()} attempt={anAttempt({checks_url: null})} />
      </MemoryRouter>,
    )
    expect(screen.queryByRole('button', {name: 'Run its checks'})).toBeNull()
  })
})
