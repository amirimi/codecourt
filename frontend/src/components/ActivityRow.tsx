import {Button} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {InternalLink} from './InternalLink'
import {InlineCode} from './journey/InlineCode'
import type {CallEntry, OtherJourney} from '../types'

function when(iso: string) {
  return new Date(iso).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})
}

export function JourneyRow({journey}: {journey: OtherJourney}) {
  const navigate = useNavigate()
  return (
    <li className="activity-row">
      <div className="activity-main">
        <p className="activity-title">
          <InternalLink to={journey.url}>{journey.title}</InternalLink>
        </p>
        <p className="activity-stage">
          {journey.completed}/{journey.total} completed
        </p>
      </div>
      <div className="activity-side">
        <Button size="small" trailingVisual={ArrowRightIcon} onClick={() => navigate(journey.url)} aria-label={`Continue: ${journey.title}`}>
          Continue
        </Button>
      </div>
    </li>
  )
}

export function CallRow({entry}: {entry: CallEntry}) {
  return (
    <li className="activity-row">
      <div className="activity-main">
        <p className="activity-kind">{entry.journey}</p>
        <p className="activity-title">
          <InternalLink to={entry.url}>
            <InlineCode text={entry.title} />
          </InternalLink>
        </p>
        <p className="activity-stage">
          Your call: <InlineCode text={entry.direction} />
        </p>
      </div>
      <div className="activity-side">
        <span className="mono">{when(entry.at)}</span>
      </div>
    </li>
  )
}
