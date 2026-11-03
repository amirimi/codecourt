import {useState, type FormEvent, type KeyboardEvent, type ReactNode} from 'react'
import {TextInput} from '@primer/react'
import {CheckIcon, ChevronRightIcon, PlusIcon} from '@primer/octicons-react'
import type {AddAnswer, OfferedTopic, TopicGroup, TopicLabel} from '../../types'

const OPEN_GROUPS: TopicGroup[] = ['repositories', 'licode']

const GROUP_LABELS: Record<TopicGroup, string> = {
  repositories: 'In your repositories',
  licode: 'On LiCode',
  more: 'More from your repositories',
  added: 'Added by you',
}

type Add = (text: string, asTyped: boolean) => Promise<AddAnswer>

interface Props {
  topics: OfferedTopic[]
  selected: ReadonlySet<string>
  onToggle: (key: string) => void
  onAdd: Add
}

function TopicChip({topic, chosen, onToggle}: {topic: OfferedTopic; chosen: boolean; onToggle: (key: string) => void}) {
  let mark = <PlusIcon size={12} />
  if (chosen) mark = <CheckIcon size={12} />
  return (
    <li>
      <button type="button" className="topic-chip" aria-pressed={chosen} onClick={() => onToggle(topic.key)}>
        <span className="topic-chip-mark" aria-hidden="true">
          {mark}
        </span>
        {topic.label}
      </button>
    </li>
  )
}

interface ChipsProps {
  topics: OfferedTopic[]
  selected: ReadonlySet<string>
  onToggle: (key: string) => void
  trailing?: ReactNode
}

function Chips({topics, selected, onToggle, trailing}: ChipsProps) {
  return (
    <ul className="topic-chips">
      {topics.map((topic) => (
        <TopicChip key={topic.key} topic={topic} chosen={selected.has(topic.key)} onToggle={onToggle} />
      ))}
      {trailing && <li className="topic-chips-trailing">{trailing}</li>}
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
 * A field behind an icon button for a topic the lists do not offer. The parent folds the text into a topic. When it
 * answers with a suggestion, pressing it adds the suggested topic, and sending the same text again keeps the text.
 */
function AddTopic({onAdd}: {onAdd: Add}) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState('')
  const [suggestion, setSuggestion] = useState<TopicLabel | null>(null)
  const [busy, setBusy] = useState(false)

  function close() {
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

  if (!open) {
    return (
      <button type="button" className="topic-chip topic-add" aria-label="Add a topic" title="Add a topic" onClick={() => setOpen(true)}>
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
 * Topics as toggles. The main topics and LiCode's own stay open, and the chip for typing a topic ends the first of
 * them. The rest of a person's repository tags wait behind a collapsed line, and topics added by hand come last.
 */
export function TopicPicker({topics, selected, onToggle, onAdd}: Props) {
  const of = (group: TopicGroup) => topics.filter((topic) => topic.group === group)
  const more = of('more')
  const [moreOpen] = useState(() => more.some((topic) => selected.has(topic.key)))
  const host = OPEN_GROUPS.find((group) => of(group).length > 0)
  const adding = <AddTopic onAdd={onAdd} />
  return (
    <div className="topic-groups">
      {OPEN_GROUPS.map((group) => {
        let trailing: ReactNode = null
        if (group === host) trailing = adding
        return (
          <Group key={group} group={group} topics={of(group)} labelled>
            <Chips topics={of(group)} selected={selected} onToggle={onToggle} trailing={trailing} />
          </Group>
        )
      })}
      <Group group="more" topics={more} labelled={false}>
        <details className="topic-more" open={moreOpen}>
          <summary>
            <ChevronRightIcon size={14} className="topic-more-chevron" />
            {more.length} more from your repositories
          </summary>
          <Chips topics={more} selected={selected} onToggle={onToggle} />
        </details>
      </Group>
      <Group group="added" topics={of('added')} labelled>
        <Chips topics={of('added')} selected={selected} onToggle={onToggle} />
      </Group>
      {host === undefined && adding}
    </div>
  )
}
