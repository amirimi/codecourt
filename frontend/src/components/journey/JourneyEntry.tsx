import type {PropsWithChildren} from 'react'
import {Button} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {InternalLink} from '../InternalLink'
import {InlineCode} from './InlineCode'
import {JourneyProgressLine} from './JourneyProgress'
import type {OtherJourney, JourneySummary} from '../../types'

type Emphasis = 'primary' | 'quiet'

function actionLabel(summary: JourneySummary) {
  const next = summary.progress.next
  if (!next) return null
  if (summary.progress.completed === 0) return 'Start the journey'
  return `Continue with case ${next.position}`
}

function buttonVariant(emphasis: Emphasis) {
  if (emphasis === 'primary') return 'primary'
  return 'default'
}

function NextAction({summary, emphasis}: {summary: JourneySummary; emphasis: Emphasis}) {
  const navigate = useNavigate()
  const label = actionLabel(summary)
  const next = summary.progress.next
  if (!label || !next) {
    return (
      <p className="journey-entry-done">
        Completed · <InternalLink to={summary.url}>Review a case</InternalLink>
      </p>
    )
  }
  return (
    <div className="journey-entry-action">
      <Button variant={buttonVariant(emphasis)} trailingVisual={ArrowRightIcon} onClick={() => navigate(next.url)}>
        {label}
      </Button>
      <span className="note">
        <InlineCode text={next.title} />
      </span>
    </div>
  )
}

export function caseCount(total: number) {
  if (total === 1) return '1 case'
  return `${total} cases`
}

/** The journey as Home and Journeys introduce it: where it leads, where the learner stands, and the next case. */
export function JourneyEntry({
  summary,
  emphasis,
  others,
  children,
}: PropsWithChildren<{summary: JourneySummary; emphasis: Emphasis; others: OtherJourney[]}>) {
  return (
    <section className="journey-entry" aria-labelledby={`journey-entry-${summary.key}`}>
      <div className="journey-entry-text">
        <p className="eyebrow">{caseCount(summary.progress.total)}</p>
        <h2 className="display display-medium" id={`journey-entry-${summary.key}`}>
          <InternalLink to={summary.url}>{summary.title}</InternalLink>
        </h2>
        <p className="journey-entry-destination">{summary.destination}</p>
        {children}
        {others.length > 0 && (
          <p className="journey-entry-others">
            Other journeys:{' '}
            {others.map((other, index) => (
              <span key={other.key}>
                {index > 0 && ' · '}
                <InternalLink to={other.url}>{other.title}</InternalLink> {other.completed}/{other.total}
              </span>
            ))}
          </p>
        )}
      </div>
      <div className="journey-entry-progress">
        <JourneyProgressLine progress={summary.progress} arriving={null} />
        <NextAction summary={summary} emphasis={emphasis} />
      </div>
    </section>
  )
}
