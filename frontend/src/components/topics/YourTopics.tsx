import {IconButton} from '@primer/react'
import {PencilIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import type {TopicLabel} from '../../types'

export const SHOWN_TOPICS = 4

/** The learner's topics in the eyebrow's place, at most four by name, with an edit control beside them. */
export function YourTopics({topics}: {topics: TopicLabel[]}) {
  const navigate = useNavigate()
  const shown = topics.slice(0, SHOWN_TOPICS)
  const more = topics.length - shown.length
  return (
    <div className="your-topics">
      <p className="eyebrow your-topics-list" aria-label="Your topics">
        {shown.map((topic) => topic.label).join(' · ')}
        {more > 0 && <span className="your-topics-more"> +{more}</span>}
      </p>
      <IconButton
        icon={PencilIcon}
        size="small"
        variant="invisible"
        aria-label="Edit your topics"
        onClick={() => navigate('/settings/topics')}
      />
    </div>
  )
}
