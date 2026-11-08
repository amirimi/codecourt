import {render, screen} from '@testing-library/react'
import {describe, expect, it} from 'vitest'
import {TrackProgressLine, completedLabel, streakLabel} from './TrackProgress'
import type {TrackProgress, TrackStepState} from '../../types'

function progress(states: TrackStepState[], streak: number): TrackProgress {
  return {
    total: states.length,
    completed: states.filter((state) => state === 'done').length,
    finished: states.every((state) => state === 'done'),
    streak,
    next: null,
    steps: states.map((state, index) => ({
      key: `case-${index + 1}`,
      position: index + 1,
      title: `Case ${index + 1}`,
      topic: '',
      url: `/cases/case-${index + 1}`,
      state,
    })),
  }
}

describe('track progress', () => {
  it('reads as a familiar count', () => {
    expect(completedLabel(progress(['done', 'done', 'done', 'next', 'open'], 0))).toBe('3/5 completed')
  })

  it('names a streak only once there is one', () => {
    expect(streakLabel(0)).toBeNull()
    expect(streakLabel(1)).toBe('1-day streak')
    expect(streakLabel(4)).toBe('4-day streak')
  })

  it('shows the count, the streak and each step state without any guilt line', () => {
    render(<TrackProgressLine progress={progress(['done', 'done', 'next', 'open', 'open'], 2)} arriving={null} />)
    expect(screen.getByRole('img', {name: '2/5 completed'})).toHaveAttribute('title', '2/5 completed')
    expect(screen.getByRole('img', {name: '2-day streak'})).toBeInTheDocument()
    expect(screen.getByRole('list', {name: 'Track progress, 2/5 completed'})).toBeInTheDocument()
    expect(screen.getAllByRole('listitem').map((item) => item.getAttribute('data-state'))).toEqual([
      'done',
      'done',
      'next',
      'open',
      'open',
    ])
    expect(screen.queryByText(/missed|lost|broke/i)).toBeNull()
  })

  it('marks the step that has just been completed so it can fill in', () => {
    render(<TrackProgressLine progress={progress(['done', 'next', 'open'], 0)} arriving="case-1" />)
    const [first, second] = screen.getAllByRole('listitem')
    expect(first).toHaveClass('is-arriving')
    expect(second).not.toHaveClass('is-arriving')
    expect(screen.queryByText(/streak/)).toBeNull()
  })
})
