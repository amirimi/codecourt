import {Fragment} from 'react'
import {Button} from '@primer/react'
import {ArrowLeftIcon, ArrowRightIcon, LightBulbIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {ShareButton} from '../share/ShareButton'
import {journeyPage} from '../share/shareLink'
import {InternalLink} from '../InternalLink'
import {AfterJourney} from '../journey/AfterJourney'
import {CaseSource} from '../journey/CaseSource'
import {Citation} from '../journey/Citation'
import {Illustration} from '../journey/Illustration'
import {InlineCode} from '../journey/InlineCode'
import {KeptCall} from '../journey/JourneyCall'
import {JourneyProgressLine} from '../journey/JourneyProgress'
import {citeKey} from '../journey/cite'
import {Glyph, Pictograph, outcomeIcon, sourceIcon} from '../journey/pictographs'
import type {FollowingJourney, Journey, JourneyAttempt, JourneyCase, JourneyProgress, UnwindCite, UnwindEvent} from '../../types'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

interface Props {
  journey: Journey
  journeyCase: JourneyCase
  attempt: JourneyAttempt
  progress: JourneyProgress
  following: FollowingJourney | null
  arriving: string | null
  step: number
  onStep: (index: number) => void
  onShowCite: (cite: UnwindCite) => void
}

/** An ISO date as the page prints it, such as 20 May 2024, the same in every timezone. */
export function eventDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number)
  return `${day} ${MONTHS[month - 1]} ${year}`
}

/** How many steps Unwind holds: the kept call, then each event. */
export function unwindSteps(attempt: JourneyAttempt) {
  return attempt.unwind.events.length + 1
}

function NextAction({progress, following}: {progress: JourneyProgress; following: FollowingJourney | null}) {
  const navigate = useNavigate()
  if (progress.next) {
    const next = progress.next
    return (
      <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(next.url)}>
        Next: case {next.position}
      </Button>
    )
  }
  return <AfterJourney following={following} size="medium" />
}

function Story({event, journeyCase, onShowCite}: {event: UnwindEvent; journeyCase: JourneyCase; onShowCite: (cite: UnwindCite) => void}) {
  return (
    <div className="unwind-story">
      {event.date && <p className="unwind-when">{eventDate(event.date)}</p>}
      <h3 className="unwind-title" id="unwind-title">
        <InlineCode text={event.title} />
      </h3>
      <p className="unwind-text">
        <InlineCode text={event.text} />
      </p>
      {event.cites.length > 0 && (
        <ul className="journey-cites" aria-label="Lines this rests on">
          {event.cites.map((cite) => (
            <li key={citeKey(cite)}>
              <Citation cite={cite} journeyCase={journeyCase} onShow={onShowCite} />
            </li>
          ))}
        </ul>
      )}
      {event.sources.map((source) => (
        <Fragment key={source.url}>
          <a className="unwind-source" href={source.url} target="_blank" rel="noreferrer">
            <Glyph icon={sourceIcon(source.kind)} />
            {source.label}
          </a>
          <blockquote className="unwind-quote">
            <InlineCode text={source.quote} />
          </blockquote>
        </Fragment>
      ))}
    </div>
  )
}

function SceneOf({event, drawing, journeyCase, onShowCite}: {event: UnwindEvent; drawing: string | null; journeyCase: JourneyCase; onShowCite: (cite: UnwindCite) => void}) {
  if (!event.scene || !drawing) return null
  return (
    <Illustration
      key={event.scene.key}
      label={journeyCase.illustration?.label ?? event.scene.label}
      svg={drawing}
      scenes={[event.scene]}
      journeyCase={journeyCase}
      onShowCite={onShowCite}
    />
  )
}

function Lesson({attempt}: {attempt: JourneyAttempt}) {
  return (
    <div className="unwind-lesson">
      <Pictograph icon={LightBulbIcon} label="Worth keeping" />
      <p>
        <InlineCode text={attempt.lesson} />
      </p>
    </div>
  )
}

function EventCard({event, last, attempt, journeyCase, onShowCite}: {event: UnwindEvent; last: boolean; attempt: JourneyAttempt; journeyCase: JourneyCase; onShowCite: (cite: UnwindCite) => void}) {
  return (
    <article className="unwind-card" aria-labelledby="unwind-title">
      <Story event={event} journeyCase={journeyCase} onShowCite={onShowCite} />
      {event.aside && (
        <p className="unwind-aside">
          <InlineCode text={event.aside} />
        </p>
      )}
      <SceneOf event={event} drawing={attempt.unwind.illustration} journeyCase={journeyCase} onShowCite={onShowCite} />
      {last && <Lesson attempt={attempt} />}
    </article>
  )
}

/**
 * What became of the change, one step at a time, after the learner keeps a call. The first step sets the call beside
 * what the project did, and each later step is one event. Each source link is followed by the words it is quoted for,
 * so a reader who never clicks still reads them. The last step names the lesson, and its next action takes the place
 * the forward button held, so the primary button never moves.
 */
export function UnwindPanel({journey, journeyCase, attempt, progress, following, arriving, step, onStep, onShowCite}: Props) {
  const {unwind} = attempt
  const total = unwindSteps(attempt)
  const last = step === total - 1
  const event = unwind.events[step - 1]
  return (
    <section className="unwind" aria-labelledby="unwind-heading">
      <div className="unwind-head">
        <h2 className="unwind-heading" id="unwind-heading" tabIndex={-1}>
          <Glyph icon={outcomeIcon(unwind.outcome)} />
          {unwind.heading}
        </h2>
        <CaseSource provenance={attempt.provenance} checkedThrough={unwind.checked_through} />
      </div>
      <div className="unwind-body">
        {step === 0 && <KeptCall journeyCase={journeyCase} attempt={attempt} />}
        {event && <EventCard event={event} last={last} attempt={attempt} journeyCase={journeyCase} onShowCite={onShowCite} />}
      </div>
      <div className="unwind-controls">
        <Button leadingVisual={ArrowLeftIcon} disabled={step === 0} onClick={() => onStep(step - 1)}>
          Earlier
        </Button>
        <span className="unwind-count">
          {step + 1} of {total}
        </span>
        {!last && (
          <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => onStep(step + 1)}>
            What happened next
          </Button>
        )}
        {last && <NextAction progress={progress} following={following} />}
      </div>
      <div className="journey-result-progress">
        <JourneyProgressLine progress={progress} arriving={arriving} size="small" />
        {progress.finished && (
          <>
            <p className="journey-finished-line">
              <InternalLink to={journey.url}>Journey complete</InternalLink>
            </p>
            <ShareButton page={journeyPage(journey.url, journey.title, progress.total, journey.language)} label="Share this journey" text="Share" look="default" />
          </>
        )}
      </div>
    </section>
  )
}
