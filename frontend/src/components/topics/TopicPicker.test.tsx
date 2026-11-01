import {fireEvent, render, screen, within} from '@testing-library/react'
import {describe, expect, it, vi} from 'vitest'
import type {OfferedTopic} from '../../types'
import {TopicPicker} from './TopicPicker'

const MATCHED: OfferedTopic[] = [
  {key: 'python', label: 'Python', group: 'matched'},
  {key: 'go', label: 'Go', group: 'matched'},
]
const CLOSE: OfferedTopic[] = [{key: 'django', label: 'Django', group: 'close'}]
const OTHER: OfferedTopic[] = [{key: 'php', label: 'PHP', group: 'other'}]

function pick(topics: OfferedTopic[], selected: string[]) {
  const onToggle = vi.fn()
  render(<TopicPicker topics={topics} selected={new Set(selected)} onToggle={onToggle} />)
  return onToggle
}

describe('the topic picker', () => {
  it('groups topics by why they are offered, in that order', () => {
    pick([...OTHER, ...CLOSE, ...MATCHED], [])
    const groups = screen.getAllByRole('group')
    expect(groups.map((group) => group.getAttribute('aria-label'))).toEqual([
      'In your repositories',
      'Close to them',
      'More topics',
    ])
    expect(within(groups[0]).getAllByRole('button').map((button) => button.textContent)).toEqual(['Python', 'Go'])
  })

  it('labels no group when every topic is offered for the same reason', () => {
    pick(OTHER, [])
    expect(screen.getByRole('group', {name: 'Topics'})).toBeInTheDocument()
    expect(screen.queryByText('More topics')).not.toBeInTheDocument()
  })

  it('shows each topic as a toggle that reports whether it is chosen', () => {
    const onToggle = pick(MATCHED, ['go'])
    expect(screen.getByRole('button', {name: 'Go'})).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', {name: 'Python'})).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(screen.getByRole('button', {name: 'Python'}))
    expect(onToggle).toHaveBeenCalledWith('python')
  })
})
