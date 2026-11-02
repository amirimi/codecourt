import {fireEvent, render, screen, within} from '@testing-library/react'
import {describe, expect, it, vi} from 'vitest'
import type {OfferedTopic} from '../../types'
import {TopicPicker} from './TopicPicker'

const MINE: OfferedTopic[] = [
  {key: 'python', label: 'Python', group: 'repositories'},
  {key: 'llm', label: 'Large Language Model', group: 'repositories'},
]
const LICODE: OfferedTopic[] = [{key: 'asyncio', label: 'asyncio', group: 'licode'}]
const SAVED: OfferedTopic[] = [{key: 'php', label: 'PHP', group: 'saved'}]

function pick(topics: OfferedTopic[], selected: string[]) {
  const onToggle = vi.fn()
  render(<TopicPicker topics={topics} selected={new Set(selected)} onToggle={onToggle} />)
  return onToggle
}

describe('the topic picker', () => {
  it('groups topics by where they come from, in that order', () => {
    pick([...SAVED, ...LICODE, ...MINE], [])
    const groups = screen.getAllByRole('group')
    expect(groups.map((group) => group.getAttribute('aria-label'))).toEqual(['In your repositories', 'On LiCode', 'Saved earlier'])
    expect(within(groups[0]).getAllByRole('button').map((button) => button.textContent)).toEqual(['Python', 'Large Language Model'])
  })

  it('labels a group even when it is the only one', () => {
    pick(LICODE, [])
    expect(screen.getByRole('group', {name: 'On LiCode'})).toBeInTheDocument()
    expect(screen.getByText('On LiCode')).toBeInTheDocument()
  })

  it('shows each topic as a toggle that reports whether it is chosen', () => {
    const onToggle = pick(MINE, ['llm'])
    expect(screen.getByRole('button', {name: 'Large Language Model'})).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', {name: 'Python'})).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(screen.getByRole('button', {name: 'Python'}))
    expect(onToggle).toHaveBeenCalledWith('python')
  })
})
