import {Fragment} from 'react'
import {Button} from '@primer/react'
import {ArrowLeftIcon, ArrowRightIcon, LightBulbIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {ShareButton} from '../share/ShareButton'
import {journeyPage} from '../share/shareLink'
import {CaseSource} from './CaseSource'
import {Illustration} from './Illustration'
import {InlineCode} from './InlineCode'
import {JourneyProgressLine} from './JourneyProgress'
import {Citation} from './Citation'
import {citeKey} from './cite'
import {Glyph, Pictograph, eventIcon, outcomeIcon, sourceIcon} from './pictographs'
import type {Journey, JourneyAttempt, JourneyCase, JourneyProgress, UnwindCite, UnwindEvent} from '../../types'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

interface Props {
  journey: Journey
  journeyCase: JourneyCase
  attempt: JourneyAttempt
  progress: JourneyProgress
  arriving: string | null
  event: number
  onEvent: (index: number) => void
  onShowCite: (cite: UnwindCite) => void
}

/** An ISO date as the page prints it, such as 20 May 2024, the same in every timezone. */
export function eventDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number)
  return `${day} ${MONTHS[month - 1]} ${year}`
}

function NextAction({journey, progress}: {journey: Journey; progress: JourneyProgress}) {
  const navigate = useNavigate()
  if (progress.next) {
    const next = progress.next
    return (
      <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(next.url)}>
        Next: case {next.position}
      </Button>
    )
  }
  return (
    <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(journey.url)}>
      See the finished journey
    </Button>
  )
}

function currentStep(index: number, current: number) {
  if (index === current) return 'step'
  return undefined
}

function Timeline({events, current, onEvent}: {events: UnwindEvent[]; current: number; onEvent: (index: number) => void}) {
  return (
    <nav className="unwind-tabs" aria-label="Unwind events">
      {events.map((event, index) => (
        <button
          key={event.title}
          type="button"
          className="unwind-tab"
          aria-current={currentStep(index, current)}
          onClick={() => onEvent(index)}
        >
          <small>
            {event.date && eventDate(event.date)}
            {event.kind && <Glyph icon={eventIcon(event.kind)} />}
          </small>
          <b>{event.tab}</b>
        </button>
      ))}
    </nav>
  )
}

function Story({event, dated, journeyCase, onShowCite}: {event: UnwindEvent; dated: boolean; journeyCase: JourneyCase; onShowCite: (cite: UnwindCite) => void}) {
  return (
    <div className="unwind-story">
      {dated && event.date && <p className="unwind-when">{eventDate(event.date)}</p>}
      <h3 className="unwind-title">{event.title}</h3>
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

function Ending({attempt}: {attempt: JourneyAttempt}) {
  return (
    <>
      <p className="unwind-echo">
        <InlineCode text={attempt.echo} />
      </p>
      <div className="unwind-lesson">
        <Pictograph icon={LightBulbIcon} label="Worth keeping" />
        <p>
          <InlineCode text={attempt.lesson} />
        </p>
      </div>
    </>
  )
}

/**
 * What became of the change, one event at a time, after the learner keeps a call. Each source link is followed by the
 * words it is quoted for, so a reader who never clicks still reads them. The last event compares the call with what
 * happened and offers the next case.
 */
export function Unwind({journey, journeyCase, attempt, progress, arriving, event, onEvent, onShowCite}: Props) {
  const {unwind} = attempt
  const count = unwind.events.length
  const several = count > 1
  const shown = unwind.events[event]
  const last = event === count - 1
  return (
    <section className="unwind" aria-labelledby="unwind-heading">
      <p className="rail-heading">Unwind</p>
      <h2 className="unwind-heading" id="unwind-heading" tabIndex={-1}>
        <Glyph icon={outcomeIcon(unwind.outcome)} />
        {unwind.heading}
      </h2>
      <CaseSource provenance={attempt.provenance} checkedThrough={unwind.checked_through} />
      {several && <Timeline events={unwind.events} current={event} onEvent={onEvent} />}
      {several && (
        <div className="unwind-controls">
          <Button leadingVisual={ArrowLeftIcon} disabled={event === 0} onClick={() => onEvent(event - 1)}>
            Earlier
          </Button>
          {!last && (
            <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => onEvent(event + 1)}>
              What happened next
            </Button>
          )}
        </div>
      )}
      <article className="unwind-card" data-scene={shown.scene !== null} aria-labelledby="unwind-title">
        <Story event={shown} dated={!several} journeyCase={journeyCase} onShowCite={onShowCite} />
        {(shown.aside || shown.scene || last) && (
          <aside className="unwind-aside">
            {shown.aside && (
              <p>
                <InlineCode text={shown.aside} />
              </p>
            )}
            <SceneOf event={shown} drawing={unwind.illustration} journeyCase={journeyCase} onShowCite={onShowCite} />
            {last && <Ending attempt={attempt} />}
          </aside>
        )}
      </article>
      {last && (
        <div className="unwind-next">
          <NextAction journey={journey} progress={progress} />
        </div>
      )}
      <div className="journey-result-progress">
        <JourneyProgressLine progress={progress} arriving={arriving} size="small" />
        {progress.finished && (
          <>
            <p className="journey-finished-line">
              <strong>Journey complete.</strong>
            </p>
            <ShareButton page={journeyPage(journey.url, journey.title, progress.total, journey.language)} label="Share this journey" text="Share" look="default" />
          </>
        )}
      </div>
    </section>
  )
}
