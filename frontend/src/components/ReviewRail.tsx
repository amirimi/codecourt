import type {ReactNode} from 'react'
import {Button, FormControl, IconButton, Stack, Textarea} from '@primer/react'
import {XIcon} from '@primer/octicons-react'
import {ConfidenceScale} from './ConfidenceScale'
import {useFocusWhen} from '../focus'
import {MachineFindings} from './MachineFindings'
import type {CitedLine, Decision, Judgment, ReviewItem} from '../types'

export const decisions: Array<{value: Decision; label: string}> = [
  {value: 'merge', label: 'Merge'},
  {value: 'request_changes', label: 'Request changes'},
  {value: 'need_context', label: 'Need more context'},
]

export const REASON_LIMIT = 600

export interface Answer {
  decision: Decision | null
  reason: string
  confidence: number | null
}

export function decisionLabel(decision: Decision | null) {
  return decisions.find((option) => option.value === decision)?.label ?? ''
}

/** The choice and, when one is set, the confidence, as "Request changes · Leaning". */
export function answerLine(answer: Answer, confidenceLabels: Record<string, string>) {
  const parts = [decisionLabel(answer.decision)]
  if (answer.confidence !== null) parts.push(confidenceLabels[String(answer.confidence)])
  return parts.join(' · ')
}

interface Props {
  item: ReviewItem
  elapsed: string
  judgment: Judgment | null
  answer: Answer
  confidenceLabels: Record<string, string>
  guest: boolean
  submitting: boolean
  focusSubmit: boolean
  status: string
  citedLines: CitedLine[]
  openedFindings: Set<string>
  outcome: ReactNode
  onAnswerChange: (answer: Answer) => void
  onSubmit: () => void
  onOpenFinding: (key: string) => void
  onCitedLinesChange: (lines: CitedLine[]) => void
  onShowLine: (line: CitedLine) => void
}

function citationLabel(line: CitedLine) {
  return `${line.path}:${line.line}`
}

function submitLabel(guest: boolean) {
  if (guest) return 'Sign in to submit'
  return 'Submit answer'
}

function Prepare({answer, confidenceLabels, guest, submitting, focusSubmit, status, onAnswerChange, onSubmit}: Pick<
  Props,
  'answer' | 'confidenceLabels' | 'guest' | 'submitting' | 'focusSubmit' | 'status' | 'onAnswerChange' | 'onSubmit'
>) {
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
        <Stack gap="condensed">
          <h2 className="rail-heading" id="answer-heading">
            Your answer
          </h2>
          <div role="group" aria-labelledby="answer-heading" className="answer-choices">
            {decisions.map((choice) => (
              <Button
                key={choice.value}
                type="button"
                className="split-button"
                block
                alignContent="start"
                aria-pressed={answer.decision === choice.value}
                variant={answer.decision === choice.value ? 'primary' : 'default'}
                disabled={submitting}
                onClick={() => onAnswerChange({...answer, decision: choice.value})}
              >
                {choice.label}
              </Button>
            ))}
          </div>
        </Stack>
        <FormControl>
          <FormControl.Label>Reason · optional</FormControl.Label>
          <Textarea
            block
            rows={3}
            maxLength={REASON_LIMIT}
            resize="vertical"
            value={answer.reason}
            placeholder="What made you pause, or proceed?"
            onChange={(event) => onAnswerChange({...answer, reason: event.target.value})}
          />
        </FormControl>
        <ConfidenceScale
          optional
          labels={confidenceLabels}
          value={answer.confidence}
          onChange={(level) => onAnswerChange({...answer, confidence: level})}
        />
        <Stack gap="condensed">
          <Button
            ref={submitRef}
            type="submit"
            variant="primary"
            block
            loading={submitting}
            disabled={answer.decision === null}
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

function Submitted({judgment}: {judgment: Judgment}) {
  return (
    <div className="submitted-answer">
      <p className="submitted-answer-line">
        <span className="rail-heading" role="heading" aria-level={2}>
          Your answer
        </span>{' '}
        <strong>{judgment.decision_label}</strong>
        {judgment.confidence_label ? ` · ${judgment.confidence_label}` : ''}
      </p>
      {judgment.reason && <p className="submitted-answer-reason">“{judgment.reason}”</p>}
    </div>
  )
}

function Evidence({citedLines, locked, onCitedLinesChange, onShowLine}: {
  citedLines: CitedLine[]
  locked: boolean
  onCitedLinesChange: (lines: CitedLine[]) => void
  onShowLine: (line: CitedLine) => void
}) {
  if (citedLines.length === 0) return null
  return (
    <div className="railbox">
      <Stack gap="condensed">
        <h2 className="rail-heading">Evidence · {citedLines.length}</h2>
        <Stack gap="none">
          {citedLines.map((line) => (
            <Stack
              key={`${line.path}-${line.side}-${line.line}`}
              className="citation-row"
              direction="horizontal"
              align="center"
              justify="space-between"
              gap="condensed"
            >
              <button
                type="button"
                className="link-button citation-link"
                aria-label={`Show ${citationLabel(line)} in the change`}
                onClick={() => onShowLine(line)}
              >
                {citationLabel(line)}
              </button>
              {!locked && (
                <IconButton
                  size="small"
                  variant="invisible"
                  icon={XIcon}
                  aria-label={`Remove the citation on ${citationLabel(line)}`}
                  onClick={() => onCitedLinesChange(citedLines.filter((candidate) => candidate !== line))}
                />
              )}
            </Stack>
          ))}
        </Stack>
      </Stack>
    </div>
  )
}

export function ReviewRail(props: Props) {
  const {item, elapsed, judgment, citedLines, openedFindings} = props
  const evidence = (
    <Evidence
      citedLines={citedLines}
      locked={judgment !== null}
      onCitedLinesChange={props.onCitedLinesChange}
      onShowLine={props.onShowLine}
    />
  )
  const findings = (
    <MachineFindings findings={item.findings} silence={item.silence} opened={openedFindings} onOpen={props.onOpenFinding} />
  )

  if (judgment) {
    return (
      <Stack gap="normal">
        <Submitted judgment={judgment} />
        {props.outcome}
        {evidence}
        {findings}
      </Stack>
    )
  }

  return (
    <Stack gap="normal">
      <Stack direction="horizontal" align="center" justify="space-between" gap="condensed">
        <span className="tag">{item.tier}</span>
        <span className="timer" aria-label={`Elapsed review time ${elapsed}`}>
          {elapsed}
        </span>
      </Stack>
      {findings}
      <Prepare {...props} />
      {evidence}
    </Stack>
  )
}
