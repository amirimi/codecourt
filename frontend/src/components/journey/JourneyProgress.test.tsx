import {render, screen} from '@testing-library/react'
import {describe, expect, it} from 'vitest'
import {JourneyProgressLine, completedLabel, streakLabel} from './JourneyProgress'
import type {JourneyProgress, JourneyStepState} from '../../types'

function progress(states: JourneyStepState[], total: number, streak: number): JourneyProgress {
  return {
    total,
    completed: states.filter((state) => state === 'done').length,
    finished: states.length === total && states.every((state) => state === 'done'),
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

describe('journey progress', () => {
  it('reads as a familiar count', () => {
    expect(completedLabel(progress(['done', 'done', 'done', 'next'], 5, 0))).toBe('3/5 completed')
  })

  it('names a streak only once there is one', () => {
    expect(streakLabel(0)).toBeNull()
    expect(streakLabel(1)).toBe('1-day streak')
    expect(streakLabel(4)).toBe('4-day streak')
  })

  it('shows the count, the streak, each reached step and an unnamed mark for each one ahead, without any guilt line', () => {
    render(<JourneyProgressLine progress={progress(['done', 'done', 'next'], 5, 2)} arriving={null} />)
    expect(screen.getByRole('img', {name: '2/5 completed'})).toHaveAttribute('title', '2/5 completed')
    expect(screen.getByRole('img', {name: '2-day streak'})).toBeInTheDocument()
    expect(screen.getByRole('list', {name: 'Journey progress, 2/5 completed'})).toBeInTheDocument()
    expect(screen.getAllByRole('listitem').map((item) => item.getAttribute('data-state'))).toEqual([
      'done',
      'done',
      'next',
      'ahead',
      'ahead',
    ])
    expect(screen.getAllByRole('listitem').slice(3).map((item) => item.getAttribute('title'))).toEqual([null, null])
    expect(screen.queryByText(/missed|lost|broke/i)).toBeNull()
  })

  it('marks the step that has just been completed so it can fill in', () => {
    render(<JourneyProgressLine progress={progress(['done', 'next'], 3, 0)} arriving="case-1" />)
    const [first, second] = screen.getAllByRole('listitem')
    expect(first).toHaveClass('is-arriving')
    expect(second).not.toHaveClass('is-arriving')
    expect(screen.queryByText(/streak/)).toBeNull()
  })
})
