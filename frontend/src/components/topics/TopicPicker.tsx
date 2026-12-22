import {useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type MouseEvent, type ReactNode} from 'react'
import {TextInput} from '@primer/react'
import {CheckIcon, ChevronRightIcon, PlusIcon} from '@primer/octicons-react'
import type {AddAnswer, OfferedTopic, TopicGroup, TopicLabel} from '../../types'

const ROW_LABEL = 'Your topics'
const OPEN_GROUPS: TopicGroup[] = ['repositories', 'codecourt']
const TRAILING_CLASS = 'topic-chips-trailing'

const GROUP_LABELS: Record<TopicGroup, string> = {
  repositories: 'In your repositories',
  codecourt: 'On CodeCourt',
  more: 'More from your repositories',
  added: 'Added by you',
}

type Add = (text: string, asTyped: boolean) => Promise<AddAnswer>
type Press = (event: MouseEvent<HTMLButtonElement>, topic: TopicLabel) => void

interface Props {
  topics: OfferedTopic[]
  selected: ReadonlySet<string>
  saveCap: number
  onToggle: (key: string) => void
  onAdd: Add
}

interface ChipProps {
  topic: TopicLabel
  chosen: boolean
  limit?: string
  onPress: Press
}

function TopicChip({topic, chosen, limit, onPress}: ChipProps) {
  let mark = <PlusIcon size={12} />
  if (chosen) mark = <CheckIcon size={12} />
  return (
    <li>
      <button
        type="button"
        className="topic-chip"
        aria-pressed={chosen}
        aria-disabled={limit !== undefined}
        title={limit}
        onClick={(event) => onPress(event, topic)}
      >
        <span className="topic-chip-mark" aria-hidden="true">
          {mark}
        </span>
        {topic.label}
      </button>
    </li>
  )
}

interface ChipsProps {
  topics: readonly TopicLabel[]
  chosen: boolean
  limit?: string
  onPress: Press
  trailing?: ReactNode
}

function Chips({topics, chosen, limit, onPress, trailing}: ChipsProps) {
  return (
    <ul className="topic-chips">
      {topics.map((topic) => (
        <TopicChip key={topic.key} topic={topic} chosen={chosen} limit={limit} onPress={onPress} />
      ))}
      {trailing && <li className={TRAILING_CLASS}>{trailing}</li>}
    </ul>
  )
}

interface GroupProps {
  group: TopicGroup
  topics: OfferedTopic[]
  labelled: boolean
  children: ReactNode
}

function Group({group, topics, labelled, children}: GroupProps) {
  if (topics.length === 0) return null
  return (
    <div role="group" aria-label={GROUP_LABELS[group]} className="topic-group">
      {labelled && (
        <p className="topic-group-label" aria-hidden="true">
          {GROUP_LABELS[group]}
        </p>
      )}
      {children}
    </div>
  )
}

/**
 * Moves focus off a chip that is about to leave its list: to the chip that takes its place, to the previous chip when
 * it was last, or to the control for typing a topic when the list is about to empty.
 */
function focusAfterLeaving(pressed: HTMLElement) {
  const item = pressed.closest('li')
  let target = item?.nextElementSibling ?? null
  if (target === null || target.classList.contains(TRAILING_CLASS)) target = item?.previousElementSibling ?? null
  if (target === null) target = pressed.closest('.topic-groups')?.querySelector(`.${TRAILING_CLASS}`) ?? null
  target?.querySelector<HTMLElement>('button, input')?.focus()
}

/**
 * A field behind an icon button for a topic the lists do not offer. The parent folds the text into a topic. When it
 * answers with a suggestion, pressing it adds the suggested topic, and sending the same text again keeps the text.
 */
function AddTopic({limit, onAdd}: {limit?: string; onAdd: Add}) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState('')
  const [suggestion, setSuggestion] = useState<TopicLabel | null>(null)
  const [busy, setBusy] = useState(false)
  const chip = useRef<HTMLButtonElement>(null)
  const returning = useRef(false)

  useEffect(() => {
    if (open || !returning.current) return
    returning.current = false
    chip.current?.focus()
  }, [open])

  function close() {
    returning.current = true
    setOpen(false)
    setText('')
    setProblem('')
    setSuggestion(null)
  }

  async function send(value: string, asTyped: boolean) {
    setBusy(true)
    const answer = await onAdd(value, asTyped)
    setBusy(false)
    switch (answer.kind) {
      case 'added':
        close()
        return
      case 'refused':
        setSuggestion(null)
        setProblem(answer.message)
        return
      case 'suggested':
        setProblem('')
        setSuggestion(answer.suggestion)
        return
      default: {
        const unhandled: never = answer
        throw new Error(`Unknown answer ${JSON.stringify(unhandled)}`)
      }
    }
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault()
    const value = text.trim()
    if (!value) return
    await send(value, suggestion !== null)
  }

  function type(value: string) {
    setText(value)
    setProblem('')
    setSuggestion(null)
  }

  function escape(event: KeyboardEvent) {
    if (event.key === 'Escape') close()
  }

  if (!open || limit !== undefined) {
    return (
      <button
        ref={chip}
        type="button"
        className="topic-chip topic-add"
        aria-label="Add a topic"
        aria-disabled={limit !== undefined}
        title={limit ?? 'Add a topic'}
        onClick={() => {
          if (limit === undefined) setOpen(true)
        }}
      >
        <PlusIcon size={14} />
      </button>
    )
  }
  return (
    <form className="topic-add-form" onSubmit={(event) => void submit(event)}>
      <TextInput
        aria-label="Topic to add"
        placeholder="kubernetes"
        value={text}
        autoFocus
        disabled={busy}
        onChange={(event) => type(event.target.value)}
        onKeyDown={escape}
        trailingAction={<TextInput.Action icon={CheckIcon} aria-label="Add this topic" onClick={() => void submit()} disabled={busy} />}
      />
      {problem && (
        <p className="topic-add-problem" role="alert">
          {problem}
        </p>
      )}
      {suggestion && (
        <p className="topic-add-suggestion" role="status">
          Did you mean{' '}
          <button type="button" className="link-button" onClick={() => void send(suggestion.key, true)} disabled={busy}>
            {suggestion.label}
          </button>
          ?
        </p>
      )}
    </form>
  )
}

/**
 * Topics as toggles. A chosen topic sits in the row at the top, which ends in the chip for typing one, and leaves its
 * group until it is removed. The main topics and CodeCourt's own stay open, the rest of a person's repository tags wait
 * behind a collapsed line, and topics added by hand come last. Every change is named in a status line for screen
 * readers. Chips that would pass the saving limit stay focusable, because focus can land on one, and do nothing.
 */
export function TopicPicker({topics, selected, saveCap, onToggle, onAdd}: Props) {
  const [announced, setAnnounced] = useState('')
  const labels = new Map(topics.map((topic) => [topic.key, topic.label]))
  const row = [...selected].map((key) => ({key, label: labels.get(key) ?? key}))
  const unchosen = (group: TopicGroup) => topics.filter((topic) => topic.group === group && !selected.has(topic.key))
  const more = unchosen('more')
  let limit: string | undefined
  if (selected.size >= saveCap) limit = `You can save up to ${saveCap} topics`

  const press: Press = (event, topic) => {
    const leaving = selected.has(topic.key)
    if (!leaving && limit !== undefined) return
    focusAfterLeaving(event.currentTarget)
    onToggle(topic.key)
    if (leaving) {
      setAnnounced(`${topic.label} removed from your topics`)
    } else {
      setAnnounced(`${topic.label} added to your topics`)
    }
  }

  const add: Add = async (text, asTyped) => {
    const answer = await onAdd(text, asTyped)
    if (answer.kind === 'added') setAnnounced(`${answer.topic.label} added to your topics`)
    return answer
  }

  return (
    <div className="topic-groups">
      <p className="visually-hidden" role="status">
        {announced}
      </p>
      <div role="group" aria-label={ROW_LABEL} className="topic-group">
        <p className="topic-group-label" aria-hidden="true">
          {ROW_LABEL}
        </p>
        <Chips topics={row} chosen onPress={press} trailing={<AddTopic limit={limit} onAdd={add} />} />
      </div>
      {OPEN_GROUPS.map((group) => (
        <Group key={group} group={group} topics={unchosen(group)} labelled>
          <Chips topics={unchosen(group)} chosen={false} limit={limit} onPress={press} />
        </Group>
      ))}
      <Group group="more" topics={more} labelled={false}>
        <details className="topic-more">
          <summary>
            <ChevronRightIcon size={14} className="topic-more-chevron" />
            {more.length} more from your repositories
          </summary>
          <Chips topics={more} chosen={false} limit={limit} onPress={press} />
        </details>
      </Group>
      <Group group="added" topics={unchosen('added')} labelled>
        <Chips topics={unchosen('added')} chosen={false} limit={limit} onPress={press} />
      </Group>
    </div>
  )
}
