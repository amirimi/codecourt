import {useState} from 'react'
import {Button, Stack, TextInput} from '@primer/react'
import {decisionLabel, decisions as choices} from '../ReviewRail'
import {useFocusWhen, useSubmitFocus} from '../../focus'
import {SignInDialog} from '../account/SignInDialog'
import {useIdentity} from '../../identity/IdentityProvider'
import {recordStep} from '../../interactions'
import {settledOnCurrent} from '../../investigation/describe'
import {clearPreparedCall, loadPreparedCall, savePreparedCall, type PreparedCall} from '../../practice/preparedAnswer'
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

function submitLabel(guest: boolean) {
  if (guest) return 'Sign in to submit'
  return 'Submit call'
}

function Chooser({busy, guest, focusSubmit, prepared, onPrepared, onSubmit, onCancel}: {
  busy: boolean
  guest: boolean
  focusSubmit: boolean
  prepared: PreparedCall
  onPrepared: (prepared: PreparedCall) => void
  onSubmit: () => void
  onCancel?: () => void
}) {
  const submitRef = useFocusWhen<HTMLButtonElement>(focusSubmit)
  return (
    <Stack
      as="form"
      gap="condensed"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit()
      }}
    >
      <Stack direction="horizontal" gap="condensed" wrap="wrap" role="group" aria-label="Your call">
        {choices.map((choice) => (
          <Button
            key={choice.value}
            type="button"
            size="small"
            aria-pressed={prepared.decision === choice.value}
            variant={prepared.decision === choice.value ? 'primary' : 'default'}
            disabled={busy}
            onClick={() => onPrepared({...prepared, decision: choice.value})}
          >
            {choice.label}
          </Button>
        ))}
      </Stack>
      <TextInput
        block
        size="small"
        maxLength={280}
        value={prepared.note}
        aria-label="Reason for your call (optional)"
        placeholder="Reason (optional)"
        onChange={(event) => onPrepared({...prepared, note: event.target.value})}
      />
      <Stack direction="horizontal" gap="condensed" wrap="wrap">
        <Button ref={submitRef} type="submit" size="small" variant="primary" loading={busy} disabled={prepared.decision === null}>
          {submitLabel(guest)}
        </Button>
        {onCancel && (
          <Button type="button" size="small" variant="invisible" onClick={onCancel}>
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

const NO_CALL: PreparedCall = {decision: null, note: ''}

export function CallPanel({investigationCase, investigation, busy, isNext, status, onDecide, onSelectRun, onShowView}: Props) {
  const {me} = useIdentity()
  const guest = me.owner.kind === 'guest'
  const [prepared, setPrepared] = useState<PreparedCall>(() => loadPreparedCall(investigation.id) ?? NO_CALL)
  const [changing, setChanging] = useState(() => loadPreparedCall(investigation.id) !== null)
  const [signingIn, setSigningIn] = useState(false)
  const [focusSubmit] = useSubmitFocus(guest, prepared.decision !== null, changing && prepared.decision !== null)
  const settled = settledOnCurrent(investigation.runs)
  const observed = settled.at(-1) ?? null
  const {call} = investigation
  const covering = investigation.decisions.find((decision) => decision.seq === call.call) ?? null
  const earlier = investigation.decisions.filter((decision) => decision.seq !== call.call)
  const requirement = investigationCase.requirement

  function prepare(next: PreparedCall) {
    setPrepared(next)
    savePreparedCall(investigation.id, next)
  }

  async function decide(decision: Decision, note: string) {
    if (await onDecide(decision, note.trim() || null)) {
      clearPreparedCall(investigation.id)
      setPrepared(NO_CALL)
      setChanging(false)
    }
  }

  function submit() {
    if (prepared.decision === null) return
    if (guest) {
      savePreparedCall(investigation.id, prepared)
      recordStep('sign_in_prompted', investigationCase.key)
      setSigningIn(true)
      return
    }
    void decide(prepared.decision, prepared.note)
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
                      if (last) void decide(last.decision, '')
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
                guest={guest}
                focusSubmit={focusSubmit}
                prepared={prepared}
                onPrepared={prepare}
                onSubmit={submit}
                onCancel={changing && call.status !== 'none' ? () => setChanging(false) : undefined}
              />
            )}
          </dd>
        </dl>
        <EarlierCalls calls={earlier} />
        <p className="form-status" role="status">
          {status}
        </p>
      </Stack>
      {signingIn && <SignInDialog answer={decisionLabel(prepared.decision)} onClose={() => setSigningIn(false)} />}
    </section>
  )
}
