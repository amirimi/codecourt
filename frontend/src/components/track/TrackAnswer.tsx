import {Button, Stack} from '@primer/react'
import {KeybindingHint} from '@primer/react/experimental'
import {InlineCode} from './InlineCode'
import type {TrackCase} from '../../types'

interface Props {
  trackCase: TrackCase
  total: number
  chosen: string | null
  hintOpen: boolean
  guest: boolean
  submitting: boolean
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

/** The question and its three answers. Keys 1 to 3 choose and only Submit records anything. */
export function TrackAnswer({trackCase, total, chosen, hintOpen, guest, submitting, status, onChoose, onOpenHint, onSubmit}: Props) {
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
        <Stack gap="condensed">
          <p className="rail-heading">
            Case {trackCase.position} of {total}
          </p>
          <h2 className="track-question" id="track-question">
            <InlineCode text={trackCase.question} />
          </h2>
        </Stack>
        <div role="group" aria-labelledby="track-question" className="track-answers">
          {trackCase.answers.map((answer, index) => (
            <Button
              key={answer.key}
              type="button"
              className="track-answer"
              block
              alignContent="start"
              aria-pressed={chosen === answer.key}
              variant={answerVariant(chosen === answer.key)}
              trailingVisual={<KeybindingHint keys={String(index + 1)} />}
              disabled={submitting}
              onClick={() => onChoose(answer.key)}
            >
              {answer.label}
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
            type="submit"
            variant="primary"
            block
            loading={submitting}
            disabled={chosen === null}
            trailingVisual={<KeybindingHint keys="Mod+Enter" />}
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
