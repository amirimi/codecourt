import {type RefObject, useRef, useState} from 'react'
import {AnchoredOverlay, Button, TextInput} from '@primer/react'
import {InlineCode} from './InlineCode'
import {Glyph, directionIcon} from './pictographs'
import {useFocusWhen} from '../../focus'
import {ReportCase} from '../ReportCase'
import {ShareIconButton} from '../share/ShareIconButton'
import {challengePage} from '../share/shareLink'
import type {JourneyAttempt, JourneyCase} from '../../types'

export const NOTE_LIMIT = 280

interface Props {
  journeyCase: JourneyCase
  chosen: string | null
  note: string
  guest: boolean
  open: boolean
  submitting: boolean
  focusSubmit: boolean
  status: string
  onOpen: (open: boolean) => void
  onChoose: (key: string) => void
  onNote: (note: string) => void
  onSubmit: () => void
}

const CHOOSE_FIRST = 'Choose a direction first.'

function submitLabel(guest: boolean) {
  if (guest) return 'Sign in to submit'
  return 'Submit'
}

function submitClass(submitting: boolean) {
  if (submitting) return 'journey-submit is-submitting'
  return 'journey-submit'
}

/** The label of the direction waiting to be submitted, as the sign-in dialog shows it. */
export function ChosenDirection({journeyCase, chosen}: Pick<Props, 'journeyCase' | 'chosen'>) {
  const direction = journeyCase.directions.find((option) => option.key === chosen)
  if (!direction) return null
  return <InlineCode text={direction.label} />
}

/**
 * The call in the case's bar: one Make your call button that opens a popover below it with the two to four ungraded
 * directions on the number keys, an optional note and Submit. Escape closes it and keeps the choice. Nothing here says
 * which direction is sound, because none is graded.
 */
export function JourneyCall(props: Props) {
  const {journeyCase, chosen, note, guest, open, submitting, focusSubmit, status} = props
  const submitRef = useFocusWhen<HTMLButtonElement>(focusSubmit && open)
  const firstRef = useRef<HTMLInputElement>(null)
  const directionsRef = useRef<HTMLFieldSetElement>(null)
  const [missing, setMissing] = useState(false)
  let said = status
  if (missing && chosen === null) said = CHOOSE_FIRST
  let initialFocus: RefObject<HTMLElement | null> = firstRef
  if (focusSubmit) initialFocus = submitRef
  return (
    <section className="journey-call" aria-label="Call">
      <AnchoredOverlay
        open={open}
        onOpen={() => props.onOpen(true)}
        onClose={() => props.onOpen(false)}
        side="outside-bottom"
        align="end"
        width="xlarge"
        focusTrapSettings={{initialFocusRef: initialFocus}}
        overlayProps={{role: 'dialog', 'aria-label': 'Make your call', className: 'journey-popover'}}
        renderAnchor={(anchorProps) => (
          <Button {...anchorProps} variant="primary" className="journey-call-open">
            Make your call
          </Button>
        )}
      >
        <form
          className="journey-popover-form"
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
          <fieldset ref={directionsRef} className="journey-directions" aria-label="Directions" disabled={submitting}>
            {journeyCase.directions.map((direction, index) => (
              <label key={direction.key} className="journey-direction" data-chosen={chosen === direction.key}>
                <input
                  ref={index === 0 ? firstRef : undefined}
                  type="radio"
                  name="direction"
                  value={direction.key}
                  checked={chosen === direction.key}
                  onChange={() => props.onChoose(direction.key)}
                />
                <span className="journey-direction-key" aria-hidden="true">
                  {index + 1}
                </span>
                <span className="journey-direction-text">
                  <span className="journey-direction-label">
                    <Glyph icon={directionIcon(direction.key)} />
                    <InlineCode text={direction.label} />
                  </span>{' '}
                  <span className="journey-direction-detail">
                    <InlineCode text={direction.detail} />
                  </span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="journey-call-row">
            <TextInput
              className="journey-call-note"
              aria-label="Your condition or concern (optional)"
              placeholder="What would need to hold true? (optional)"
              maxLength={NOTE_LIMIT}
              value={note}
              disabled={submitting}
              onChange={(event) => props.onNote(event.target.value)}
              block
            />
            <Button ref={submitRef} type="submit" variant="primary" className={submitClass(submitting)} aria-disabled={submitting}>
              {submitLabel(guest)}
            </Button>
          </div>
          <p className="form-status" role="status">
            {said}
          </p>
        </form>
      </AnchoredOverlay>
    </section>
  )
}

/** Where the button stood once the call is kept: the call in one quiet line that opens the first step of Unwind. */
export function KeptLine({attempt, onShow}: {attempt: JourneyAttempt; onShow: () => void}) {
  return (
    <button type="button" className="journey-kept-line" onClick={onShow}>
      <span className="journey-kept-line-label">Your call:</span> <InlineCode text={attempt.direction_label} />
    </button>
  )
}

/**
 * The submitted call beside what the project did, at the same weight, then the echo of the call. Nothing says whether
 * the two match. Share and the report flag close the line.
 */
export function KeptCall({journeyCase, attempt}: {journeyCase: JourneyCase; attempt: JourneyAttempt}) {
  return (
    <section className="journey-kept" id="comparison" tabIndex={-1} aria-label="Your call">
      <dl className="journey-comparison">
        <div>
          <dt className="rail-heading">Your call</dt>
          <dd>
            <strong>
              <InlineCode text={attempt.direction_label} />
            </strong>
            {attempt.note && <span className="journey-kept-note"> “{attempt.note}”</span>}
          </dd>
        </div>
        <div>
          <dt className="rail-heading">{attempt.taken.heading}</dt>
          <dd>
            <strong>
              <InlineCode text={attempt.taken.label} />
            </strong>
          </dd>
        </div>
      </dl>
      <p className="journey-echo">
        <InlineCode text={attempt.echo} />
      </p>
      <div className="journey-kept-actions">
        <div className="result-actions">
          <ShareIconButton page={challengePage(`/cases/${journeyCase.key}`, journeyCase.title)} label="Share this case" />
          <ReportCase key={attempt.id} attemptId={attempt.id} initial={attempt.report} />
        </div>
      </div>
    </section>
  )
}
