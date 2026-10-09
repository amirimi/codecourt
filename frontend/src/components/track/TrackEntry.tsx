import {Button} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {InternalLink} from '../InternalLink'
import {TrackProgressLine, resultLabel} from './TrackProgress'
import type {OtherTrack, TrackSummary} from '../../types'

type Emphasis = 'primary' | 'quiet'

function actionLabel(summary: TrackSummary) {
  const next = summary.progress.next
  if (!next) return null
  if (summary.progress.completed === 0) return 'Start the track'
  return `Continue with case ${next.position}`
}

function buttonVariant(emphasis: Emphasis) {
  if (emphasis === 'primary') return 'primary'
  return 'default'
}

function NextAction({summary, emphasis}: {summary: TrackSummary; emphasis: Emphasis}) {
  const navigate = useNavigate()
  const label = actionLabel(summary)
  const next = summary.progress.next
  if (!label || !next) {
    return (
      <p className="track-entry-done">
        Completed · {resultLabel(summary.progress)} · <InternalLink to={summary.url}>Review a case</InternalLink>
      </p>
    )
  }
  return (
    <div className="track-entry-action">
      <Button variant={buttonVariant(emphasis)} trailingVisual={ArrowRightIcon} onClick={() => navigate(next.url)}>
        {label}
      </Button>
      <span className="note">{next.title}</span>
    </div>
  )
}

/** The track as Home and Practice introduce it: where it leads, where the learner stands, and the next case. */
export function TrackEntry({summary, emphasis, others}: {summary: TrackSummary; emphasis: Emphasis; others: OtherTrack[]}) {
  return (
    <section className="track-entry" aria-labelledby={`track-entry-${summary.key}`}>
      <div className="track-entry-text">
        <p className="eyebrow">Practice track · {summary.progress.total} related cases</p>
        <h2 className="display display-medium" id={`track-entry-${summary.key}`}>
          <InternalLink to={summary.url}>{summary.title}</InternalLink>
        </h2>
        <p className="track-entry-destination">{summary.destination}</p>
        {others.length > 0 && (
          <p className="track-entry-others">
            Other tracks:{' '}
            {others.map((other, index) => (
              <span key={other.key}>
                {index > 0 && ' · '}
                <InternalLink to={other.url}>{other.title}</InternalLink> {other.completed}/{other.total}
              </span>
            ))}
          </p>
        )}
      </div>
      <div className="track-entry-progress">
        <TrackProgressLine progress={summary.progress} arriving={null} />
        <NextAction summary={summary} emphasis={emphasis} />
      </div>
    </section>
  )
}
