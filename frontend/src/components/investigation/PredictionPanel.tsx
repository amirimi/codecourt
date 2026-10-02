import {useState, type FormEvent} from 'react'
import {Button, Stack, TextInput} from '@primer/react'
import {ConfidenceScale} from '../ConfidenceScale'
import type {Investigation, InvestigationCase, PredictionRecord, RevisionRecord} from '../../types'

export interface Expectancy {
  expectation: string
  confidence: number | null
  note: string | null
}

interface ComposerProps {
  investigationCase: InvestigationCase
  purpose: 'predict' | 'revise'
  busy: boolean
  onSubmit: (value: Expectancy) => void
  onSkip?: () => void
  onCancel?: () => void
}

function Composer({investigationCase, purpose, busy, onSubmit, onSkip, onCancel}: ComposerProps) {
  const [expectation, setExpectation] = useState<string | null>(null)
  const [confidence, setConfidence] = useState<number | null>(null)
  const [note, setNote] = useState('')
  const name = `${purpose}-expectation`
  const chosen = investigationCase.predictions.find((option) => option.key === expectation) ?? null

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!chosen) return
    let rated = confidence
    if (chosen.uncertain) rated = null
    onSubmit({expectation: chosen.key, confidence: rated, note: note.trim() || null})
  }

  return (
    <form className="expectancy-form" onSubmit={submit}>
      <fieldset>
        <legend className="visually-hidden">{investigationCase.question}</legend>
        {investigationCase.predictions.map((option) => (
          <label key={option.key} className={expectation === option.key ? 'choice on' : 'choice'}>
            <input
              type="radio"
              name={name}
              value={option.key}
              checked={expectation === option.key}
              onChange={() => setExpectation(option.key)}
            />
            <span>{option.label}</span>
          </label>
        ))}
      </fieldset>
      {chosen && !chosen.uncertain && (
        <ConfidenceScale
          labels={investigationCase.confidence_labels}
          value={confidence}
          onChange={(level) => setConfidence((current) => (current === level ? null : level))}
          optional
        />
      )}
      {chosen && (
        <TextInput
          block
          size="small"
          maxLength={280}
          value={note}
          aria-label="Why, in a few words (optional)"
          placeholder="Why, in a few words (optional)"
          onChange={(event) => setNote(event.target.value)}
        />
      )}
      <Stack direction="horizontal" gap="condensed" wrap="wrap" align="center">
        <Button type="submit" size="small" variant="primary" disabled={!chosen} loading={busy}>
          {purpose === 'predict' ? 'Record prediction' : 'Add revision'}
        </Button>
        {onSkip && (
          <Button type="button" size="small" variant="invisible" disabled={busy} onClick={onSkip}>
            Skip prediction
          </Button>
        )}
        {onCancel && (
          <Button type="button" size="small" variant="invisible" disabled={busy} onClick={onCancel}>
            Cancel
          </Button>
        )}
      </Stack>
    </form>
  )
}

function snapshotNote(record: {snapshot: string; on_current_snapshot: boolean}) {
  if (record.on_current_snapshot) return `on ${record.snapshot}`
  return `on ${record.snapshot}, earlier code`
}

function recordedSummary(prediction: PredictionRecord) {
  if (prediction.skipped) return 'Skipped'
  if (prediction.confidence_label) return `${prediction.label} · ${prediction.confidence_label}`
  return prediction.label
}

function Recorded({prediction}: {prediction: PredictionRecord}) {
  return (
    <details className="expectancy expectancy--original details-disclosure">
      <summary>
        <span className="expectancy-label">{recordedSummary(prediction)}</span>
      </summary>
      <p className="mono">Before any evidence · {snapshotNote(prediction)}</p>
      {prediction.skipped ? (
        <p className="note">No expectation is on record, so this investigation says nothing about what you expected.</p>
      ) : (
        <p className="note">
          {prediction.confidence_label ?? 'No confidence given'}
          {prediction.note ? ` · “${prediction.note}”` : ''}
        </p>
      )}
    </details>
  )
}

function RevisionEntry({revision, index}: {revision: RevisionRecord; index: number}) {
  return (
    <li className="expectancy expectancy--revision">
      <p className="mono">
        Revision {index + 1} · after run {revision.after_run} · {snapshotNote(revision)}
      </p>
      <p className="expectancy-label">{revision.label}</p>
      <p className="note">
        {revision.confidence_label ?? 'No confidence given'}
        {revision.note ? ` · “${revision.note}”` : ''}
      </p>
    </li>
  )
}

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
  busy: 'predict' | 'revise' | null
  isNext: boolean
  status: string
  onPredict: (value: Expectancy) => void
  onSkip: () => void
  onRevise: (value: Expectancy) => Promise<boolean>
}

export function PredictionPanel({investigationCase, investigation, busy, isNext, status, onPredict, onSkip, onRevise}: Props) {
  const [revising, setRevising] = useState(false)
  const {prediction, revisions, runs} = investigation

  return (
    <section className={isNext ? 'railbox is-next' : 'railbox'} id="prediction" tabIndex={-1} aria-labelledby="prediction-heading">
      <Stack gap="condensed">
        <h2 className="rail-heading" id="prediction-heading">
          {prediction === null ? 'Your prediction' : 'Your expectation'}
        </h2>
        {prediction === null ? (
          <>
            <p className="note">Answer before any check runs. Later revisions sit beside it.</p>
            <Composer
              investigationCase={investigationCase}
              purpose="predict"
              busy={busy === 'predict'}
              onSubmit={onPredict}
              onSkip={onSkip}
            />
          </>
        ) : (
          <>
            <Recorded prediction={prediction} />
            {!prediction.on_current_snapshot && (
              <p className="stale-note" role="note">
                Made on {prediction.snapshot}, earlier code than you are reviewing now.
              </p>
            )}
          </>
        )}
        {revisions.length > 0 && (
          <details className="details-disclosure">
            <summary>
              Revisions · {revisions.length} · latest {revisions[revisions.length - 1].label}
            </summary>
            <ol className="revision-list">
              {revisions.map((revision, index) => (
                <RevisionEntry key={revision.seq} revision={revision} index={index} />
              ))}
            </ol>
          </details>
        )}
        {prediction !== null && runs.length > 0 && !revising && (
          <Button size="small" variant="invisible" alignContent="start" onClick={() => setRevising(true)}>
            Revise your expectation
          </Button>
        )}
        {revising && (
          <Composer
            investigationCase={investigationCase}
            purpose="revise"
            busy={busy === 'revise'}
            onSubmit={async (value) => {
              if (await onRevise(value)) setRevising(false)
            }}
            onCancel={() => setRevising(false)}
          />
        )}
        {status && (
          <p className="form-status" role="status">
            {status}
          </p>
        )}
      </Stack>
    </section>
  )
}
