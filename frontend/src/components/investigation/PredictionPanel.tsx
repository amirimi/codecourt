import {useState, type FormEvent} from 'react'
import {Button, Stack, TextInput} from '@primer/react'
import {ConfidenceScale} from '../ConfidenceScale'
import type {Expectation, Investigation, InvestigationCase, PredictionRecord, RevisionRecord} from '../../types'

export interface Expectancy {
  expectation: Expectation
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
  const [expectation, setExpectation] = useState<Expectation | null>(null)
  const [confidence, setConfidence] = useState<number | null>(null)
  const [note, setNote] = useState('')
  const name = `${purpose}-expectation`

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!expectation) return
    onSubmit({
      expectation,
      confidence: expectation === 'unsure' ? null : confidence,
      note: note.trim() || null,
    })
  }

  return (
    <form className="expectancy-form" onSubmit={submit}>
      <fieldset>
        <legend className="visually-hidden">
          {purpose === 'predict' ? 'What will the worker do?' : 'What do you now expect the worker to do?'}
        </legend>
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
      {expectation && expectation !== 'unsure' && (
        <ConfidenceScale
          labels={investigationCase.confidence_labels}
          value={confidence}
          onChange={(level) => setConfidence((current) => (current === level ? null : level))}
          optional
        />
      )}
      {expectation && (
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
        <Button type="submit" size="small" variant="primary" disabled={!expectation} loading={busy}>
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

function Recorded({prediction}: {prediction: PredictionRecord}) {
  if (prediction.skipped) {
    return (
      <div className="expectancy expectancy--original">
        <p className="mono">Before any evidence</p>
        <p className="expectancy-label">Skipped</p>
        <p className="note">No expectation is on record, so this investigation says nothing about what you expected.</p>
      </div>
    )
  }
  return (
    <div className="expectancy expectancy--original">
      <p className="mono">Before any evidence</p>
      <p className="expectancy-label">{prediction.label}</p>
      <p className="note">
        {prediction.confidence_label ?? 'No confidence given'}
        {prediction.note ? ` · “${prediction.note}”` : ''}
      </p>
    </div>
  )
}

function RevisionEntry({revision, index}: {revision: RevisionRecord; index: number}) {
  return (
    <li className="expectancy expectancy--revision">
      <p className="mono">
        Revision {index + 1} · after run {revision.after_run}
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
  busy: 'predict' | 'revise' | 'skip' | null
  isNext: boolean
  onPredict: (value: Expectancy) => void
  onSkip: () => void
  onRevise: (value: Expectancy) => Promise<boolean>
}

export function PredictionPanel({investigationCase, investigation, busy, isNext, onPredict, onSkip, onRevise}: Props) {
  const [revising, setRevising] = useState(false)
  const {prediction, revisions, runs} = investigation

  return (
    <section className={isNext ? 'railbox is-next' : 'railbox'} id="prediction" tabIndex={-1} aria-labelledby="prediction-heading">
      <Stack gap="condensed">
        <h2 className="rail-heading" id="prediction-heading">
          {prediction === null ? 'What will the worker do?' : 'Your expectation'}
        </h2>
        {prediction === null ? (
          <>
            <p className="note">Recorded before any check runs, and kept as it was. Later revisions sit beside it.</p>
            <Composer
              investigationCase={investigationCase}
              purpose="predict"
              busy={busy === 'predict'}
              onSubmit={onPredict}
              onSkip={onSkip}
            />
          </>
        ) : (
          <Recorded prediction={prediction} />
        )}
        {revisions.length > 0 && (
          <ol className="revision-list">
            {revisions.map((revision, index) => (
              <RevisionEntry key={revision.seq} revision={revision} index={index} />
            ))}
          </ol>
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
      </Stack>
    </section>
  )
}
