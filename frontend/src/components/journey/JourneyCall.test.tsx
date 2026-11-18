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
    open: true,
    submitting: false,
    focusSubmit: false,
    status: '',
    docked: false,
    onOpen: vi.fn(),
    onChoose: vi.fn(),
    onNote: vi.fn(),
    onSubmit: vi.fn(),
    ...overrides,
  }
  render(<JourneyCall {...props} />)
  return props
}

function popover() {
  return screen.getByRole('dialog', {name: 'Make your call'})
}

describe('the call at the end of the code', () => {
  it('shows only Make your call until it is pressed, then opens the popover', () => {
    const props = call({open: false})
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByRole('radio')).toBeNull()
    fireEvent.click(screen.getByRole('button', {name: 'Make your call'}))
    expect(props.onOpen).toHaveBeenCalledWith(true)
  })

  it('asks no question in words, so the directions carry the call', () => {
    call()
    expect(popover()).toBeInTheDocument()
    expect(screen.getByRole('group', {name: 'Directions'})).toBeInTheDocument()
    expect(screen.queryByRole('heading')).toBeNull()
    expect(screen.queryByText(/\?/)).toBeNull()
  })

  it('keeps a live Submit that points to the directions when none is chosen', () => {
    const props = call()
    const submit = screen.getByRole('button', {name: 'Submit'})
    fireEvent.click(submit)
    expect(props.onSubmit).not.toHaveBeenCalled()
    expect(screen.getAllByRole('radio')[0]).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent('Choose a direction first.')
  })

  it('marks each direction with the pictograph of its kind of move and its count as marks', () => {
    call()
    expect(document.querySelectorAll('.journey-direction .glyph')).toHaveLength(4)
    expect(screen.getByRole('list', {name: 'Case 1 of 4'})).toBeInTheDocument()
  })

  it('focuses Submit once a restored call is due', () => {
    call({chosen: 'narrow', focusSubmit: true})
    expect(screen.getByRole('button', {name: 'Submit'})).toHaveFocus()
  })

  it('submits the chosen direction', () => {
    const props = call({chosen: 'narrow'})
    fireEvent.click(screen.getByRole('button', {name: 'Submit'}))
    expect(props.onSubmit).toHaveBeenCalled()
  })

  it('closes on Escape and leaves the choice to its owner', () => {
    const props = call({chosen: 'narrow'})
    fireEvent.keyDown(popover(), {key: 'Escape'})
    expect(props.onOpen).toHaveBeenCalledWith(false)
    expect(props.onChoose).not.toHaveBeenCalled()
  })

  it('docks the button while the code is on screen', () => {
    call({docked: true, open: false})
    expect(screen.getByRole('region', {name: 'Call'})).toHaveAttribute('data-docked', 'true')
  })

  it('offers four directions, each with its detail, and keeps nothing until one is chosen', () => {
    const props = call()
    expect(screen.getAllByRole('radio')).toHaveLength(4)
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
  })

  it('shows progress on Submit while the call is submitted', () => {
    call({chosen: 'narrow', submitting: true})
    expect(screen.getByRole('button', {name: 'Submit'})).toHaveClass('is-submitting')
  })

  it('asks a guest to sign in to submit', () => {
    call({guest: true, chosen: 'carry'})
    expect(screen.getByRole('button', {name: 'Sign in to submit'})).toBeEnabled()
  })

  it('names no answer as right and shows no hint', () => {
    call()
    expect(screen.queryByText(/hint|correct|right answer/i)).toBeNull()
  })
})

describe('the kept call', () => {
  it('sets the call beside what the project did, with its echo and no verdict', () => {
    render(
      <MemoryRouter>
        <KeptCall journeyCase={aTrackCase()} attempt={anAttempt({note: 'Only without certificates'})} />
      </MemoryRouter>,
    )
    const line = screen.getByRole('region', {name: 'Your call'})
    expect(line).toHaveTextContent('Limit who shares a context')
    expect(line).toHaveTextContent('“Only without certificates”')
    expect(line).toHaveTextContent('What the project did')
    expect(line).toHaveTextContent('Keep the original behavior')
    expect(line).toHaveTextContent('A maintainer drafted a version of this on 29 May 2024')
    expect(line).not.toHaveTextContent(/match|correct|wrong/i)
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
