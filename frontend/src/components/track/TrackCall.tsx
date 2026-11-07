import {Button, TextInput} from '@primer/react'
import {InlineCode} from './InlineCode'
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
  onChoose: (key: string) => void
  onNote: (note: string) => void
  onSubmit: () => void
}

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
 * The call under the code: four ungraded directions on keys 1 to 4, an optional note, and Keep my call. Nothing here
 * says which direction is sound, because none is graded.
 */
export function TrackCall(props: Props) {
  const {trackCase, total, chosen, note, guest, submitting, focusSubmit, status, onChoose, onNote, onSubmit} = props
  const submitRef = useFocusWhen<HTMLButtonElement>(focusSubmit)
  return (
    <section className="track-call" aria-labelledby="track-call-title">
      <form
        onSubmit={(event) => {
          event.preventDefault()
          onSubmit()
        }}
      >
        <p className="rail-heading">
          Case {trackCase.position} of {total}
        </p>
        <h2 className="track-call-title" id="track-call-title">
          Where would you take it?
        </h2>
        <fieldset className="track-directions" aria-labelledby="track-call-title" disabled={submitting}>
          {trackCase.directions.map((direction) => (
            <label key={direction.key} className="track-direction" data-chosen={chosen === direction.key}>
              <input
                type="radio"
                name="direction"
                value={direction.key}
                checked={chosen === direction.key}
                onChange={() => onChoose(direction.key)}
              />
              <span className="track-direction-text">
                <span className="track-direction-label">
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
            onChange={(event) => onNote(event.target.value)}
            block
          />
          <Button ref={submitRef} type="submit" variant="primary" loading={submitting} disabled={chosen === null}>
            {keepLabel(guest)}
          </Button>
        </div>
        <p className="form-status" role="status">
          {status}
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
        <ShareIconButton page={challengePage(`/cases/${trackCase.key}`, trackCase.question)} label="Share this case" />
        <ReportCase key={attempt.id} target={{attempt_id: attempt.id}} initial={attempt.report} />
      </div>
    </section>
  )
}
