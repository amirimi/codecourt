import {useState} from 'react'
import {Button, Stack, TextInput} from '@primer/react'
import {decisions as choices} from '../ReviewRail'
import {settledOnCurrent} from '../../investigation/describe'
import type {Decision, Investigation, InvestigationCase, ReviewCallRecord} from '../../types'

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
  busy: boolean
  isNext: boolean
  status: string
  onDecide: (decision: Decision, note: string | null) => Promise<boolean>
  onSelectRun: (seq: number) => void
  onShowView: (view: string) => void
}

const relationSentences = {
  differs: 'On this path the observation differs from',
  meets: 'On this path the observation meets',
}

function runList(numbers: number[]) {
  if (numbers.length === 1) return `Run ${numbers[0]}`
  return `Runs ${numbers.slice(0, -1).join(', ')} and ${numbers[numbers.length - 1]}`
}

function Chooser({busy, note, onNote, onChoose, onCancel}: {
  busy: boolean
  note: string
  onNote: (note: string) => void
  onChoose: (decision: Decision) => void
  onCancel?: () => void
}) {
  return (
    <Stack gap="condensed">
      <TextInput
        block
        size="small"
        maxLength={280}
        value={note}
        aria-label="Reason for your call (optional)"
        placeholder="Reason (optional)"
        onChange={(event) => onNote(event.target.value)}
      />
      <Stack direction="horizontal" gap="condensed" wrap="wrap">
        {choices.map((choice) => (
          <Button key={choice.value} size="small" disabled={busy} onClick={() => onChoose(choice.value)}>
            {choice.label}
          </Button>
        ))}
        {onCancel && (
          <Button size="small" variant="invisible" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </Stack>
    </Stack>
  )
}

function EarlierCalls({calls}: {calls: ReviewCallRecord[]}) {
  if (calls.length === 0) return null
  return (
    <details className="earlier-calls">
      <summary>Earlier calls · {calls.length}</summary>
      <ul>
        {calls.map((call) => (
          <li key={call.seq}>
            <b>{call.label}</b> on {call.snapshot}
            {call.note ? ` · “${call.note}”` : ''}
            {call.basis === 'unknown' ? ' · recorded before calls noted what they covered' : ''}
          </li>
        ))}
      </ul>
    </details>
  )
}

function LapsedCall({investigation}: {investigation: Investigation}) {
  const last = investigation.decisions.at(-1)
  if (!last) return null
  return (
    <p className="note">
      Your <b>{last.label}</b> call was made on {last.snapshot}. {last.reasons.join(' ')} It stays in history and does not
      approve {investigation.current.snapshot_label}.
    </p>
  )
}

export function CallPanel({investigationCase, investigation, busy, isNext, status, onDecide, onSelectRun, onShowView}: Props) {
  const [note, setNote] = useState('')
  const [changing, setChanging] = useState(false)
  const settled = settledOnCurrent(investigation.runs)
  const observed = settled.at(-1) ?? null
  const {call} = investigation
  const covering = investigation.decisions.find((decision) => decision.seq === call.call) ?? null
  const earlier = investigation.decisions.filter((decision) => decision.seq !== call.call)
  const requirement = investigationCase.requirement

  async function decide(decision: Decision) {
    if (await onDecide(decision, note.trim() || null)) {
      setNote('')
      setChanging(false)
    }
  }

  return (
    <section className={isNext ? 'railbox is-next' : 'railbox'} id="call" tabIndex={-1} aria-labelledby="call-heading">
      <Stack gap="condensed">
        <h2 className="rail-heading" id="call-heading">
          Observed, intended, decided
        </h2>
        <dl className="three-lines">
          <dt>Observed on {investigation.current.snapshot_label}</dt>
          <dd>
            {observed ? (
              <>
                {observed.interpretation.reason}{' '}
                <button type="button" className="link-button" onClick={() => onSelectRun(observed.seq)}>
                  run {observed.number}
                </button>
              </>
            ) : (
              'No run on this code has settled the question yet.'
            )}
          </dd>
          <dt>Intended</dt>
          <dd>
            <b>{requirement.id}</b> {requirement.text}{' '}
            <button type="button" className="link-button" onClick={() => onShowView('requirement')}>
              {requirement.source}
            </button>
            <span className="note block-note">
              Authored requirement, under the assumption stated with the question.
              {observed && observed.interpretation.requirement !== 'no_bearing'
                ? ` ${relationSentences[observed.interpretation.requirement]} ${requirement.id}.`
                : ''}
            </span>
          </dd>
          <dt>Your call</dt>
          <dd>
            {call.status === 'current' && covering && !changing && (
              <Stack gap="none">
                <span>
                  <b>{covering.label}</b> on {covering.snapshot}
                  {covering.note ? ` · “${covering.note}”` : ''}
                </span>
                {call.newer_evidence_runs.length > 0 && (
                  <span className="note">
                    {runList(call.newer_evidence_runs)} arrived after this call. Change it if that evidence matters.
                  </span>
                )}
                <Button size="small" variant="invisible" alignContent="start" onClick={() => setChanging(true)}>
                  Change your call
                </Button>
              </Stack>
            )}
            {call.status === 'needs_reaffirmation' && !changing && (
              <div className="reaffirm-box">
                <LapsedCall investigation={investigation} />
                <Stack direction="horizontal" gap="condensed" wrap="wrap">
                  <Button
                    size="small"
                    variant={isNext ? 'primary' : 'default'}
                    disabled={busy}
                    id="reaffirm-button"
                    onClick={() => {
                      const last = investigation.decisions.at(-1)
                      if (last) void decide(last.decision)
                    }}
                  >
                    Reaffirm {investigation.decisions.at(-1)?.label}
                  </Button>
                  <Button size="small" variant="invisible" onClick={() => setChanging(true)}>
                    Choose again
                  </Button>
                </Stack>
              </div>
            )}
            {(call.status === 'none' || changing) && (
              <Chooser
                busy={busy}
                note={note}
                onNote={setNote}
                onChoose={(decision) => void decide(decision)}
                onCancel={changing ? () => setChanging(false) : undefined}
              />
            )}
          </dd>
        </dl>
        <EarlierCalls calls={earlier} />
        <p className="form-status" role="status">
          {status}
        </p>
      </Stack>
    </section>
  )
}
