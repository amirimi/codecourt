import {useState} from 'react'
import {Button, Stack, TextInput} from '@primer/react'
import {decisions} from '../ReviewRail'
import {isCurrent} from '../../investigation/describe'
import type {Decision, Investigation, InvestigationCase, InvestigationRun} from '../../types'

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

function settledCancellation(runs: InvestigationRun[]) {
  return (
    runs
      .filter((run) => run.check === 'cancel' && isCurrent(run) && run.interpretation.status !== 'unresolved')
      .at(-1) ?? null
  )
}

const relationSentences = {
  differs: 'On this path the observation differs from',
  meets: 'On this path the observation meets',
}

export function CallPanel({investigationCase, investigation, busy, isNext, status, onDecide, onSelectRun, onShowView}: Props) {
  const [note, setNote] = useState('')
  const [changing, setChanging] = useState(false)
  const observed = settledCancellation(investigation.runs)
  const current = investigation.decisions.at(-1) ?? null
  const earlier = investigation.decisions.slice(0, -1)
  const requirement = investigationCase.requirement
  const choosing = current === null || changing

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
          <dt>Observed</dt>
          <dd>
            {observed ? (
              <>
                {observed.interpretation.reason}{' '}
                <button type="button" className="link-button" onClick={() => onSelectRun(observed.seq)}>
                  run {observed.number}
                </button>
              </>
            ) : (
              'Nothing on this snapshot has cancelled the request yet.'
            )}
          </dd>
          <dt>Intended</dt>
          <dd>
            <b>{requirement.id}</b> {requirement.text}{' '}
            <button type="button" className="link-button" onClick={() => onShowView('requirement')}>
              {requirement.source}
            </button>
            <span className="note block-note">
              Authored requirement. It applies while the request exclusively owns its worker.
              {observed && observed.interpretation.requirement !== 'no_bearing'
                ? ` ${relationSentences[observed.interpretation.requirement]} ${requirement.id}.`
                : ''}
            </span>
          </dd>
          <dt>Your call</dt>
          <dd>
            {current && !changing && (
              <Stack gap="none">
                <span>
                  <b>{current.label}</b>
                  {current.note ? ` · “${current.note}”` : ''}
                </span>
                {earlier.length > 0 && (
                  <span className="note">Earlier: {earlier.map((decision) => decision.label).join(', then ')}</span>
                )}
                <Button size="small" variant="invisible" alignContent="start" onClick={() => setChanging(true)}>
                  Change your call
                </Button>
              </Stack>
            )}
            {choosing && (
              <Stack gap="condensed">
                <span className="note">The observation and the requirement inform the call. The call is yours.</span>
                <TextInput
                  block
                  size="small"
                  maxLength={280}
                  value={note}
                  aria-label="Reason for your call (optional)"
                  placeholder="Reason (optional)"
                  onChange={(event) => setNote(event.target.value)}
                />
                <Stack direction="horizontal" gap="condensed" wrap="wrap">
                  {decisions.map((choice) => (
                    <Button key={choice.value} size="small" disabled={busy} onClick={() => void decide(choice.value)}>
                      {choice.label}
                    </Button>
                  ))}
                  {changing && (
                    <Button size="small" variant="invisible" onClick={() => setChanging(false)}>
                      Cancel
                    </Button>
                  )}
                </Stack>
              </Stack>
            )}
          </dd>
        </dl>
        <p className="form-status" role="status">
          {status}
        </p>
      </Stack>
    </section>
  )
}
