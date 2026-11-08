import {useRef, useState} from 'react'
import {Button, TextInput} from '@primer/react'
import {InlineCode} from './InlineCode'
import {Glyph, directionIcon} from './pictographs'
import {useFocusWhen} from '../../focus'
import {ReportCase} from '../ReportCase'
import {ShareIconButton} from '../share/ShareIconButton'
import {challengePage} from '../share/shareLink'
import type {TrackAttempt, TrackCase} from '../../types'

export const NOTE_LIMIT = 280

interface Props {
  trackCase: TrackCase
  total: number
  chosen: string | null
  note: string
  guest: boolean
  submitting: boolean
  focusSubmit: boolean
  status: string
  docked: boolean
  onChoose: (key: string) => void
  onNote: (note: string) => void
  onSubmit: () => void
  onReveal: () => void
}

const CHOOSE_FIRST = 'Choose a direction first.'

function keepLabel(guest: boolean) {
  if (guest) return 'Sign in to keep my call'
  return 'Keep my call'
}

/** The label of the direction waiting to be kept, as the sign-in dialog shows it. */
export function ChosenDirection({trackCase, chosen}: Pick<Props, 'trackCase' | 'chosen'>) {
  const direction = trackCase.directions.find((option) => option.key === chosen)
  if (!direction) return null
  return <InlineCode text={direction.label} />
}

/**
 * The call under the code: four ungraded directions on keys 1 to 4, an optional note, and Keep my call. While the
 * reader is still above it, it docks at the bottom of the screen with the labels only, and a chosen direction's detail
 * opens beneath them. Nothing here says which direction is sound, because none is graded.
 */
export function TrackCall(props: Props) {
  const {trackCase, total, chosen, note, guest, submitting, focusSubmit, status, docked} = props
  const submitRef = useFocusWhen<HTMLButtonElement>(focusSubmit)
  const directionsRef = useRef<HTMLFieldSetElement>(null)
  const [missing, setMissing] = useState(false)
  let said = status
  if (missing && chosen === null) said = CHOOSE_FIRST
  return (
    <section className="track-call" aria-label="Make your call" data-docked={docked} data-chosen={chosen !== null}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          if (chosen === null) {
            setMissing(true)
            directionsRef.current?.querySelector<HTMLInputElement>('input')?.focus()
            return
          }
          props.onSubmit()
        }}
      >
        <ol className="track-call-count" aria-label={`Case ${trackCase.position} of ${total}`}>
          {Array.from({length: total}, (_, index) => (
            <li key={index} className="track-call-mark" aria-current={index + 1 === trackCase.position ? 'step' : undefined} />
          ))}
        </ol>
        <fieldset ref={directionsRef} className="track-directions" aria-label="Directions" disabled={submitting}>
          {trackCase.directions.map((direction, index) => (
            <label
              key={direction.key}
              className="track-direction"
              data-chosen={chosen === direction.key}
              title={docked ? direction.detail.replaceAll('`', '') : undefined}
            >
              <input
                type="radio"
                name="direction"
                value={direction.key}
                checked={chosen === direction.key}
                onChange={() => props.onChoose(direction.key)}
              />
              <span className="track-direction-key" aria-hidden="true">
                {index + 1}
              </span>
              <span className="track-direction-text">
                <span className="track-direction-label">
                  <Glyph icon={directionIcon(direction.key)} />
                  <InlineCode text={direction.label} />
                </span>{' '}
                <span className="track-direction-detail">
                  <InlineCode text={direction.detail} />
                </span>
              </span>
            </label>
          ))}
        </fieldset>
        <div className="track-call-row">
          <TextInput
            className="track-call-note"
            aria-label="Your condition or concern (optional)"
            placeholder="What would need to hold true? (optional)"
            maxLength={NOTE_LIMIT}
            value={note}
            onChange={(event) => props.onNote(event.target.value)}
            block
          />
          <Button ref={submitRef} type="submit" variant="primary" loading={submitting}>
            {keepLabel(guest)}
          </Button>
        </div>
        {docked && chosen === null && (
          <Button className="track-call-reveal" variant="primary" onClick={props.onReveal}>
            Choose a direction
          </Button>
        )}
        <p className="form-status" role="status">
          {said}
        </p>
      </form>
    </section>
  )
}

/** The kept call, read back in one line under the headline, with Share and the report flag at its end. */
export function KeptCall({trackCase, attempt}: {trackCase: TrackCase; attempt: TrackAttempt}) {
  return (
    <section className="track-kept" aria-label="Your call">
      <p className="track-kept-line">
        <span className="rail-heading">Your call</span>{' '}
        <strong>
          <InlineCode text={attempt.direction_label} />
        </strong>
        {attempt.note && <span className="track-kept-note"> “{attempt.note}”</span>}
      </p>
      <div className="result-actions">
        <ShareIconButton page={challengePage(`/cases/${trackCase.key}`, trackCase.title)} label="Share this case" />
        <ReportCase key={attempt.id} target={{attempt_id: attempt.id}} initial={attempt.report} />
      </div>
    </section>
  )
}
