import {CheckIcon, PlusIcon} from '@primer/octicons-react'
import type {OfferedTopic, TopicGroup} from '../../types'

const GROUPS: TopicGroup[] = ['matched', 'close', 'other']

const GROUP_LABELS: Record<TopicGroup, string> = {
  matched: 'In your repositories',
  close: 'Close to them',
  other: 'More topics',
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
 * Topics as toggles, grouped by why each is offered: matched to the person's repositories, close to those, or neither.
 * A list offered for one reason only carries no group label.
 */
export function TopicPicker({topics, selected, onToggle}: Props) {
  const present = GROUPS.filter((group) => topics.some((topic) => topic.group === group))
  const labelled = present.length > 1 || present[0] !== 'other'
  return (
    <div className="topic-groups">
      {present.map((group) => {
        let name = 'Topics'
        if (labelled) name = GROUP_LABELS[group]
        return (
          <div key={group} role="group" aria-label={name} className="topic-group">
            {labelled && (
              <p className="topic-group-label" aria-hidden="true">
                {name}
              </p>
            )}
            <ul className="topic-chips">
              {topics
                .filter((topic) => topic.group === group)
                .map((topic) => (
                  <TopicChip key={topic.key} topic={topic} chosen={selected.has(topic.key)} onToggle={onToggle} />
                ))}
            </ul>
          </div>
        )
      })}
    </div>
  )
}
