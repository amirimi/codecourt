import {CheckIcon, PlusIcon} from '@primer/octicons-react'
import type {OfferedTopic, TopicGroup} from '../../types'

const GROUPS: TopicGroup[] = ['repositories', 'licode', 'saved']

const GROUP_LABELS: Record<TopicGroup, string> = {
  repositories: 'In your repositories',
  licode: 'On LiCode',
  saved: 'Saved earlier',
}

interface Props {
  topics: OfferedTopic[]
  selected: ReadonlySet<string>
  onToggle: (key: string) => void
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

/**
 * Topics as toggles, grouped by where each comes from: the person's own repositories, the tags LiCode's tracks use, or
 * a topic saved earlier that neither offers any more.
 */
export function TopicPicker({topics, selected, onToggle}: Props) {
  const present = GROUPS.filter((group) => topics.some((topic) => topic.group === group))
  return (
    <div className="topic-groups">
      {present.map((group) => (
        <div key={group} role="group" aria-label={GROUP_LABELS[group]} className="topic-group">
          <p className="topic-group-label" aria-hidden="true">
            {GROUP_LABELS[group]}
          </p>
          <ul className="topic-chips">
            {topics
              .filter((topic) => topic.group === group)
              .map((topic) => (
                <TopicChip key={topic.key} topic={topic} chosen={selected.has(topic.key)} onToggle={onToggle} />
              ))}
          </ul>
        </div>
      ))}
    </div>
  )
}
