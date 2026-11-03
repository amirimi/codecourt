import {act, fireEvent, render, screen, within} from '@testing-library/react'
import {describe, expect, it, vi} from 'vitest'
import type {AddAnswer, OfferedTopic} from '../../types'
import {TopicPicker} from './TopicPicker'

vi.mock('@primer/react', async () => {
  const React = await import('react')
  return {
    TextInput: Object.assign(
      ({trailingAction, ...props}: {trailingAction?: React.ReactNode} & Record<string, unknown>) =>
        React.createElement(React.Fragment, null, React.createElement('input', props), trailingAction),
      {
        Action: ({'aria-label': label, onClick}: {'aria-label': string; onClick: () => void}) =>
          React.createElement('button', {type: 'button', 'aria-label': label, onClick}),
      },
    ),
  }
})

const MINE: OfferedTopic[] = [
  {key: 'python', label: 'Python', group: 'repositories'},
  {key: 'llm', label: 'Large Language Model', group: 'repositories'},
]
const LICODE: OfferedTopic[] = [{key: 'asyncio', label: 'asyncio', group: 'licode'}]
const MORE: OfferedTopic[] = [
  {key: 'llm-gateway', label: 'llm-gateway', group: 'more'},
  {key: 'rate-limiting', label: 'rate-limiting', group: 'more'},
]
const ADDED: OfferedTopic[] = [{key: 'php', label: 'PHP', group: 'added'}]

type Add = (text: string, asTyped: boolean) => Promise<AddAnswer>

const ADDED_ANSWER: AddAnswer = {kind: 'added'}

function pick(topics: OfferedTopic[], selected: string[], onAdd: Add = vi.fn(async () => ADDED_ANSWER)) {
  const onToggle = vi.fn()
  render(<TopicPicker topics={topics} selected={new Set(selected)} onToggle={onToggle} onAdd={onAdd} />)
  return {onToggle, onAdd}
}

describe('the topic picker', () => {
  it('shows the main topics open, the rest of the repository tags collapsed with their count, then topics added by hand', () => {
    pick([...ADDED, ...MORE, ...LICODE, ...MINE], [])
    const labelled = screen.getAllByRole('group').filter((group) => group.hasAttribute('aria-label'))
    expect(labelled.map((group) => group.getAttribute('aria-label'))).toEqual([
      'In your repositories',
      'On LiCode',
      'More from your repositories',
      'Added by you',
    ])
    const more = screen.getByText(/2 more from your repositories/).closest('details')!
    expect(more).not.toHaveAttribute('open')
    const main = within(screen.getByRole('group', {name: 'In your repositories'}))
    expect(main.getAllByRole('button').map((button) => button.textContent || button.getAttribute('aria-label'))).toEqual([
      'Python',
      'Large Language Model',
      'Add a topic',
    ])
  })

  it('opens the collapsed group when it holds a chosen topic', () => {
    pick([...MINE, ...MORE], ['rate-limiting'])
    expect(screen.getByText(/2 more from your repositories/).closest('details')).toHaveAttribute('open')
  })

  it('shows each topic as a toggle that reports whether it is chosen', () => {
    const {onToggle} = pick(MINE, ['llm'])
    expect(screen.getByRole('button', {name: 'Large Language Model'})).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByRole('button', {name: 'Python'}))
    expect(onToggle).toHaveBeenCalledWith('python')
  })

  it('adds a typed topic from a field behind an icon button, and shows why one was refused', async () => {
    const onAdd = vi.fn<Add>(async (text) => {
      if (text === 'hacktoberfest') return {kind: 'refused', message: 'That is not a topic.'}
      return ADDED_ANSWER
    })
    pick(MINE, [], onAdd)
    expect(screen.queryByRole('textbox', {name: 'Topic to add'})).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', {name: 'Add a topic'}))
    const field = screen.getByRole('textbox', {name: 'Topic to add'})
    fireEvent.change(field, {target: {value: 'hacktoberfest'}})
    await act(async () => {
      fireEvent.submit(field)
    })
    expect(onAdd).toHaveBeenCalledWith('hacktoberfest', false)
    expect(screen.getByRole('alert')).toHaveTextContent('That is not a topic.')
    fireEvent.change(field, {target: {value: 'golang'}})
    await act(async () => {
      fireEvent.submit(field)
    })
    expect(onAdd).toHaveBeenLastCalledWith('golang', false)
    expect(screen.queryByRole('textbox', {name: 'Topic to add'})).not.toBeInTheDocument()
  })

  it('adds a typed topic from its check button as well as from Enter', async () => {
    const onAdd = vi.fn<Add>(async () => ADDED_ANSWER)
    pick(MINE, [], onAdd)
    fireEvent.click(screen.getByRole('button', {name: 'Add a topic'}))
    fireEvent.change(screen.getByRole('textbox', {name: 'Topic to add'}), {target: {value: 'kubernetes'}})
    await act(async () => {
      fireEvent.click(screen.getByRole('button', {name: 'Add this topic'}))
    })
    expect(onAdd).toHaveBeenCalledWith('kubernetes', false)
  })

  it('offers the tag a typo most likely meant, adds it in one press, or keeps the typed text when sent again', async () => {
    const onAdd = vi.fn<Add>(async (text, asTyped) => {
      if (text === 'kubernetez' && !asTyped) return {kind: 'suggested', suggestion: {key: 'kubernetes', label: 'Kubernetes'}}
      return ADDED_ANSWER
    })
    pick(MINE, [], onAdd)
    fireEvent.click(screen.getByRole('button', {name: 'Add a topic'}))
    const field = screen.getByRole('textbox', {name: 'Topic to add'})
    fireEvent.change(field, {target: {value: 'kubernetez'}})
    await act(async () => {
      fireEvent.submit(field)
    })
    expect(screen.getByRole('status')).toHaveTextContent('Did you mean Kubernetes?')
    await act(async () => {
      fireEvent.submit(field)
    })
    expect(onAdd).toHaveBeenLastCalledWith('kubernetez', true)
    fireEvent.click(screen.getByRole('button', {name: 'Add a topic'}))
    fireEvent.change(screen.getByRole('textbox', {name: 'Topic to add'}), {target: {value: 'kubernetez'}})
    await act(async () => {
      fireEvent.submit(screen.getByRole('textbox', {name: 'Topic to add'}))
    })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', {name: 'Kubernetes'}))
    })
    expect(onAdd).toHaveBeenLastCalledWith('kubernetes', true)
    expect(screen.queryByRole('textbox', {name: 'Topic to add'})).not.toBeInTheDocument()
  })

  it('forgets a suggestion once the text changes', async () => {
    const onAdd = vi.fn<Add>(async (_text, asTyped) => {
      if (!asTyped) return {kind: 'suggested', suggestion: {key: 'kubernetes', label: 'Kubernetes'}}
      return ADDED_ANSWER
    })
    pick(MINE, [], onAdd)
    fireEvent.click(screen.getByRole('button', {name: 'Add a topic'}))
    const field = screen.getByRole('textbox', {name: 'Topic to add'})
    fireEvent.change(field, {target: {value: 'kubernetez'}})
    await act(async () => {
      fireEvent.submit(field)
    })
    fireEvent.change(field, {target: {value: 'kubernetess'}})
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
    await act(async () => {
      fireEvent.submit(field)
    })
    expect(onAdd).toHaveBeenLastCalledWith('kubernetess', false)
  })
})
