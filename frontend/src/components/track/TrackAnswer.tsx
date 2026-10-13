import {Button, Stack} from '@primer/react'
import {InlineCode} from './InlineCode'
import {useFocusWhen} from '../../focus'
import type {TrackCase} from '../../types'

interface Props {
  trackCase: TrackCase
  total: number
  chosen: string | null
  hintOpen: boolean
  guest: boolean
  submitting: boolean
  focusSubmit: boolean
  status: string
  onChoose: (key: string) => void
  onOpenHint: () => void
  onSubmit: () => void
}

function answerVariant(chosen: boolean) {
  if (chosen) return 'primary'
  return 'default'
}

function submitLabel(guest: boolean) {
  if (guest) return 'Sign in to submit'
  return 'Submit answer'
}

/** The label of the answer waiting to be submitted. */
export function ChosenAnswer({trackCase, chosen}: Pick<Props, 'trackCase' | 'chosen'>) {
  const answer = trackCase.answers.find((option) => option.key === chosen)
  if (!answer) return null
  return <InlineCode text={answer.label} />
}

/** The question and its three answers. Keys 1 to 3 choose and only Submit records anything. */
export function TrackAnswer(props: Props) {
  const {trackCase, total, chosen, hintOpen, guest, submitting, focusSubmit, status, onChoose, onOpenHint, onSubmit} = props
  const submitRef = useFocusWhen<HTMLButtonElement>(focusSubmit)
  return (
    <div className="railbox railbox--call">
      <Stack
        as="form"
        gap="normal"
        onSubmit={(event) => {
          event.preventDefault()
          onSubmit()
        }}
      >
        <p className="rail-heading">
          Case {trackCase.position} of {total}
        </p>
        <div role="group" aria-labelledby="track-question" className="track-answers">
          {trackCase.answers.map((answer) => (
            <Button
              key={answer.key}
              type="button"
              className="track-answer"
              block
              alignContent="start"
              aria-pressed={chosen === answer.key}
              variant={answerVariant(chosen === answer.key)}
              disabled={submitting}
              onClick={() => onChoose(answer.key)}
            >
              <InlineCode text={answer.label} />
            </Button>
          ))}
        </div>
        {hintOpen && (
          <p className="track-hint" role="note">
            <InlineCode text={trackCase.hint} />
          </p>
        )}
        {!hintOpen && (
          <button type="button" className="link-button track-hint-button" onClick={onOpenHint}>
            Show a hint
          </button>
        )}
        <Stack gap="condensed">
          <Button
            ref={submitRef}
            type="submit"
            variant="primary"
            block
            loading={submitting}
            disabled={chosen === null}
          >
            {submitLabel(guest)}
          </Button>
          <p className="form-status" role="status">
            {status}
          </p>
        </Stack>
      </Stack>
    </div>
  )
}
