import {act, fireEvent, render, screen, within} from '@testing-library/react'
import {useState} from 'react'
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
const CODECOURT: OfferedTopic[] = [{key: 'asyncio', label: 'asyncio', group: 'codecourt'}]
const MORE: OfferedTopic[] = [
  {key: 'llm-gateway', label: 'llm-gateway', group: 'more'},
  {key: 'rate-limiting', label: 'rate-limiting', group: 'more'},
]
const ADDED: OfferedTopic[] = [{key: 'php', label: 'PHP', group: 'added'}]
const SAVE_CAP = 100

type Add = (text: string, asTyped: boolean) => Promise<AddAnswer>

const ADDED_ANSWER: AddAnswer = {kind: 'added', topic: {key: 'kubernetes', label: 'Kubernetes'}}

function pick(topics: OfferedTopic[], selected: string[], onAdd: Add = vi.fn(async () => ADDED_ANSWER)) {
  const onToggle = vi.fn()
  render(<TopicPicker topics={topics} selected={new Set(selected)} saveCap={SAVE_CAP} onToggle={onToggle} onAdd={onAdd} />)
  return {onToggle, onAdd}
}

function Stateful({topics, initial, saveCap = SAVE_CAP}: {topics: OfferedTopic[]; initial: string[]; saveCap?: number}) {
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set(initial))
  function toggle(key: string) {
    const next = new Set(selected)
    if (!next.delete(key)) next.add(key)
    setSelected(next)
  }
  return <TopicPicker topics={topics} selected={selected} saveCap={saveCap} onToggle={toggle} onAdd={async () => ADDED_ANSWER} />
}

function names(groupName: string) {
  const buttons = within(screen.getByRole('group', {name: groupName})).getAllByRole('button')
  return buttons.map((button) => button.textContent || button.getAttribute('aria-label'))
}

const press = (name: string) => fireEvent.click(screen.getByRole('button', {name}))

describe('the topic picker', () => {
  it('shows chosen topics in a row, then the open groups, the collapsed rest with its count, then topics added by hand', () => {
    pick([...ADDED, ...MORE, ...CODECOURT, ...MINE], ['llm'])
    const labelled = screen.getAllByRole('group').filter((group) => group.hasAttribute('aria-label'))
    expect(labelled.map((group) => group.getAttribute('aria-label'))).toEqual([
      'Your topics',
      'In your repositories',
      'On CodeCourt',
      'More from your repositories',
      'Added by you',
    ])
    expect(names('Your topics')).toEqual(['Large Language Model', 'Add a topic'])
    expect(names('In your repositories')).toEqual(['Python'])
    expect(screen.getByText(/2 more from your repositories/).closest('details')).not.toHaveAttribute('open')
  })

  it('keeps the add chip in the row when nothing is chosen, and hides a group with nothing left', () => {
    pick(MINE, [])
    expect(names('Your topics')).toEqual(['Add a topic'])
    expect(names('In your repositories')).toEqual(['Python', 'Large Language Model'])
  })

  it('moves a pressed chip to the end of the row, and returns it to its rank when pressed again', () => {
    render(<Stateful topics={[...MINE, ...CODECOURT]} initial={['asyncio']} />)
    press('Large Language Model')
    expect(names('Your topics')).toEqual(['asyncio', 'Large Language Model', 'Add a topic'])
    expect(names('In your repositories')).toEqual(['Python'])
    press('Python')
    expect(names('Your topics')).toEqual(['asyncio', 'Large Language Model', 'Python', 'Add a topic'])
    expect(screen.queryByRole('group', {name: 'In your repositories'})).not.toBeInTheDocument()
    press('Large Language Model')
    press('Python')
    expect(names('In your repositories')).toEqual(['Python', 'Large Language Model'])
    press('asyncio')
    expect(names('On CodeCourt')).toEqual(['asyncio'])
  })

  it('counts only the unchosen topics in the collapsed group, and stays collapsed when a chosen one came from it', () => {
    render(<Stateful topics={[...MINE, ...MORE]} initial={['rate-limiting']} />)
    const line = screen.getByText(/1 more from your repositories/)
    expect(line.closest('details')).not.toHaveAttribute('open')
    press('rate-limiting')
    expect(line).toHaveTextContent('2 more from your repositories')
  })

  it('shows a chosen tag the list no longer offers under its tag', () => {
    pick(MINE, ['gone-tag'])
    expect(names('Your topics')).toEqual(['gone-tag', 'Add a topic'])
  })

  it('shows a removed typed topic under Added by you', () => {
    render(<Stateful topics={[...MINE, ...ADDED]} initial={['php']} />)
    expect(screen.queryByRole('group', {name: 'Added by you'})).not.toBeInTheDocument()
    press('PHP')
    expect(names('Added by you')).toEqual(['PHP'])
  })

  it('shows each topic as a toggle that reports whether it is chosen', () => {
    const {onToggle} = pick(MINE, ['llm'])
    expect(screen.getByRole('button', {name: 'Large Language Model'})).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', {name: 'Python'})).toHaveAttribute('aria-pressed', 'false')
    press('Python')
    expect(onToggle).toHaveBeenCalledWith('python')
  })

  it('leaves focus on the chip that took the pressed chip\'s place, on the previous when it was last, then on the add chip', () => {
    const three: OfferedTopic[] = ['Ada', 'Bash', 'Cobol'].map((label) => ({key: label.toLowerCase(), label, group: 'repositories'}))
    render(<Stateful topics={three} initial={[]} />)
    press('Bash')
    expect(screen.getByRole('button', {name: 'Cobol'})).toHaveFocus()
    press('Cobol')
    expect(screen.getByRole('button', {name: 'Ada'})).toHaveFocus()
    press('Ada')
    expect(screen.getByRole('button', {name: 'Add a topic'})).toHaveFocus()
    expect(names('Your topics')).toEqual(['Bash', 'Cobol', 'Ada', 'Add a topic'])
    press('Cobol')
    expect(screen.getByRole('button', {name: 'Ada'})).toHaveFocus()
    press('Ada')
    expect(screen.getByRole('button', {name: 'Bash'})).toHaveFocus()
    press('Bash')
    expect(screen.getByRole('button', {name: 'Add a topic'})).toHaveFocus()
  })

  it('names each change in a status line', async () => {
    render(<Stateful topics={MINE} initial={[]} />)
    press('Python')
    expect(screen.getByRole('status')).toHaveTextContent('Python added to your topics')
    press('Python')
    expect(screen.getByRole('status')).toHaveTextContent('Python removed from your topics')
    press('Add a topic')
    fireEvent.change(screen.getByRole('textbox', {name: 'Topic to add'}), {target: {value: 'kubernetes'}})
    await act(async () => {
      fireEvent.submit(screen.getByRole('textbox', {name: 'Topic to add'}))
    })
    expect(screen.getByRole('status')).toHaveTextContent('Kubernetes added to your topics')
  })

  it('at the saving limit holds back unchosen chips and the add chip, and removing one frees them', () => {
    render(<Stateful topics={[...MINE, ...CODECOURT]} initial={['python', 'llm']} saveCap={2} />)
    const held = screen.getByRole('button', {name: 'asyncio'})
    const adding = screen.getByRole('button', {name: 'Add a topic'})
    expect(held).toHaveAttribute('aria-disabled', 'true')
    expect(adding).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(held)
    fireEvent.click(adding)
    expect(names('Your topics')).toEqual(['Python', 'Large Language Model', 'Add a topic'])
    expect(screen.queryByRole('textbox', {name: 'Topic to add'})).not.toBeInTheDocument()
    press('Python')
    expect(screen.getByRole('button', {name: 'asyncio'})).toHaveAttribute('aria-disabled', 'false')
    expect(screen.getByRole('button', {name: 'Add a topic'})).toHaveAttribute('aria-disabled', 'false')
  })

  it('closes an open field when a chip reaches the saving limit', () => {
    render(<Stateful topics={MINE} initial={['python']} saveCap={2} />)
    press('Add a topic')
    press('Large Language Model')
    expect(screen.queryByRole('textbox', {name: 'Topic to add'})).not.toBeInTheDocument()
    expect(screen.getByRole('button', {name: 'Add a topic'})).toHaveAttribute('aria-disabled', 'true')
  })

  it('returns focus to the add chip when the field closes', async () => {
    pick(MINE, [])
    press('Add a topic')
    fireEvent.keyDown(screen.getByRole('textbox', {name: 'Topic to add'}), {key: 'Escape'})
    expect(screen.getByRole('button', {name: 'Add a topic'})).toHaveFocus()
    press('Add a topic')
    fireEvent.change(screen.getByRole('textbox', {name: 'Topic to add'}), {target: {value: 'kubernetes'}})
    await act(async () => {
      fireEvent.submit(screen.getByRole('textbox', {name: 'Topic to add'}))
    })
    expect(screen.getByRole('button', {name: 'Add a topic'})).toHaveFocus()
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
    expect(screen.getByText(/Did you mean/)).toHaveTextContent('Did you mean Kubernetes?')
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
    expect(screen.queryByText(/Did you mean/)).not.toBeInTheDocument()
    await act(async () => {
      fireEvent.submit(field)
    })
    expect(onAdd).toHaveBeenLastCalledWith('kubernetess', false)
  })
})
