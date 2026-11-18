import {act, fireEvent, render, screen} from '@testing-library/react'
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest'
import {Illustration} from './Illustration'
import {DRAWING, aScene, aTrackCase} from './journeyFixtures'
import type {IllustrationScene} from '../../types'

vi.mock('@primer/react', () => import('../../test/primerMock'))

function drawn(scenes: IllustrationScene[] = [aScene('before', 2), aScene('after', 3)]) {
  const onShowCite = vi.fn()
  render(<Illustration label="How a request reaches its context" svg={DRAWING} scenes={scenes} journeyCase={aTrackCase()} onShowCite={onShowCite} />)
  return onShowCite
}

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('the illustration', () => {
  it('opens on the first scene’s first step with no caption', () => {
    drawn()
    expect(screen.queryByText(/Illustration/)).toBeNull()
    expect(screen.getByRole('button', {name: 'Scene before'})).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('list', {name: 'Step 1 of 2'})).toBeInTheDocument()
    expect(screen.getByRole('img', {name: 'How a request reaches its context. Step 1 of 2: Step 1 of before'})).toBeInTheDocument()
    expect(document.querySelector('[data-part="r1"]')).toHaveClass('is-lit')
  })

  it('steps forward and back, and a new scene starts again at its first step', () => {
    drawn()
    fireEvent.click(screen.getByRole('button', {name: 'Next step'}))
    expect(screen.getByRole('list', {name: 'Step 2 of 2'})).toBeInTheDocument()
    expect(screen.getByRole('button', {name: 'Next step'})).toBeDisabled()
    fireEvent.click(screen.getByRole('button', {name: 'Previous step'}))
    expect(screen.getByRole('list', {name: 'Step 1 of 2'})).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', {name: 'Next step'}))
    fireEvent.click(screen.getByRole('button', {name: 'Scene after'}))
    expect(screen.getByRole('list', {name: 'Step 1 of 3'})).toBeInTheDocument()
  })

  it('moves only when Replay is pressed, one step every 2.4 seconds, and stops at the last step', () => {
    drawn([aScene('after', 3)])
    act(() => vi.advanceTimersByTime(10_000))
    expect(screen.getByRole('list', {name: 'Step 1 of 3'})).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', {name: 'Replay'}))
    act(() => vi.advanceTimersByTime(2_400))
    expect(screen.getByRole('list', {name: 'Step 2 of 3'})).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(2_400))
    expect(screen.getByRole('list', {name: 'Step 3 of 3'})).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(10_000))
    expect(screen.getByRole('list', {name: 'Step 3 of 3'})).toBeInTheDocument()
    expect(screen.getByRole('button', {name: 'Replay'})).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', {name: 'Replay'}))
    expect(screen.getByRole('list', {name: 'Step 1 of 3'})).toBeInTheDocument()
    expect(screen.getByRole('button', {name: 'Pause'})).toBeInTheDocument()
  })

  it('shows one scene by its label, with no scene choice', () => {
    drawn([aScene('certificate', 2)])
    expect(screen.queryByRole('button', {name: 'Scene certificate'})).toBeNull()
    expect(screen.getByText('Scene certificate')).toBeInTheDocument()
  })

  it('sends a step’s citation to the code it names', () => {
    const onShowCite = drawn()
    fireEvent.click(screen.getByRole('button', {name: 'Show src/requests/adapters.py:25 in the change'}))
    expect(onShowCite).toHaveBeenCalledWith({kind: 'diff', path: 'src/requests/adapters.py', side: 'new', line: 25})
  })
})
