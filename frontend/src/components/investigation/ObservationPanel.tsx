import {forwardRef} from 'react'
import {Button, Stack} from '@primer/react'
import {BookmarkIcon} from '@primer/octicons-react'
import {InternalLink} from '../InternalLink'
import {canKeep, lowerFirst, observedNothing, provenanceLabel, statusLabels, versionsSentence} from '../../investigation/describe'
import {ObservationTable} from './ObservationTable'
import {SourceView} from './SourceView'
import type {Investigation, InvestigationCase, InvestigationRun, PredictionRecord} from '../../types'

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
  run: InvestigationRun | null
  fresh: boolean
  keeping: boolean
  isNext: boolean
  keepStatus: string
  onSelectRun: (seq: number) => void
  onKeep: (seq: number) => void
}

function Result({investigationCase, run}: {investigationCase: InvestigationCase; run: InvestigationRun}) {
  if (run.outcome.status === 'harness_failure') {
    return (
      <div className="failure-box">
        <p>
          <b>The harness failed.</b> {run.outcome.detail} Nothing was observed about either version.
        </p>
      </div>
    )
  }
  return (
    <ObservationTable
      rows={run.outcome.table}
      snapshot={run.snapshot}
      comparisonShort={investigationCase.comparison_short}
      sentence={`${versionsSentence(run)} The comparison is ${lowerFirst(investigationCase.comparison_label)}`}
    />
  )
}

function expectationLine(prediction: PredictionRecord | null, run: InvestigationRun) {
  if (prediction === null) return null
  if (prediction.snapshot !== run.snapshot) {
    return `Your prediction was made on ${prediction.snapshot}. This run is ${run.snapshot}, so it speaks about different code.`
  }
  if (prediction.skipped) return 'You skipped the prediction, so there is no earlier expectation to set this against.'
  const confidence = prediction.confidence_label ? ` · ${prediction.confidence_label}` : ''
  return `Set against your prediction on this code: ${prediction.label}${confidence}.`
}

function Provenance({run}: {run: InvestigationRun}) {
  const {execution} = run
  return (
    <details className="provenance-details">
      <summary>Provenance and trace</summary>
      <dl className="facts">
        <dt>Observed</dt>
        <dd>{execution.label}</dd>
        {execution.command && (
          <>
            <dt>Command</dt>
            <dd className="mono">{execution.command}</dd>
          </>
        )}
        <dt>Limits</dt>
        <dd>{execution.limits.join(', ')}</dd>
        <dt>Duration</dt>
        <dd>{run.duration_ms} ms</dd>
      </dl>
      {execution.note && <p className="note">{execution.note}</p>}
      {run.outcome.status === 'completed' ? (
        <div className="trace-grid">
          {(['proposed', 'comparison'] as const).map((name) => {
            const outcome = run.outcome
            if (outcome.status !== 'completed') return null
            return (
              <div key={name}>
                <p className="trace-name">{name === 'proposed' ? 'Proposed' : 'Comparison'}</p>
                <ol className="trace">
                  {outcome.trace[name].map((entry, index) => (
                    <li key={index}>{entry}</li>
                  ))}
                </ol>
              </div>
            )
          })}
        </div>
      ) : (
        <>
          <p className="note">
            Failure kind {run.outcome.kind}
            {run.outcome.exit_status === null ? '' : `, exit status ${run.outcome.exit_status}`}.
          </p>
          {run.outcome.stderr && <pre className="stderr">{run.outcome.stderr}</pre>}
        </>
      )}
    </details>
  )
}

function KeepFooter({run, keeping, isNext, keepStatus, onKeep}: Pick<Props, 'keeping' | 'isNext' | 'keepStatus' | 'onKeep'> & {run: InvestigationRun}) {
  if (run.kept_as) {
    return (
      <p className="mono">
        Kept as a check · <InternalLink to={`/checks/${run.kept_as}`}>open the record →</InternalLink>
      </p>
    )
  }
  if (run.stale_reasons.length > 0) {
    return <p className="note">Earlier evidence can be read here but not kept. Run the check again to keep it.</p>
  }
  if (!canKeep(run)) return <p className="note">A harness failure observed nothing, so there is nothing to keep.</p>
  return (
    <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap" className="keep-row">
      <Button
        size="small"
        variant={isNext ? 'primary' : 'default'}
        leadingVisual={BookmarkIcon}
        loading={keeping}
        onClick={() => onKeep(run.seq)}
        id="keep-button"
      >
        Keep this check
      </Button>
      <span className="note">Saves the claim, code, test, runtime, observation and limits.</span>
      <span className="form-status" role="status">
        {keepStatus}
      </span>
    </Stack>
  )
}

export const ObservationPanel = forwardRef<HTMLHeadingElement, Props>(function ObservationPanel(props, headingRef) {
  const {investigationCase, investigation, run, fresh, onSelectRun} = props
  if (run === null) {
    return (
      <section className="observation observation--empty" id="observation" aria-labelledby="observation-heading">
        <h2 className="rail-heading" id="observation-heading" ref={headingRef} tabIndex={-1}>
          Observation
        </h2>
        <p className="note">No check has run yet. Each observation appears here, beside the code it ran.</p>
      </section>
    )
  }
  const stale = run.stale_reasons.length > 0
  const {interpretation} = run
  const expectation = expectationLine(investigation.prediction, run)
  return (
    <section
      className={props.isNext && observedNothing(run) ? 'observation is-next' : 'observation'}
      id="observation"
      aria-labelledby="observation-heading"
    >
      <div className="observation-head">
        <h2 className="observation-title" id="observation-heading" ref={headingRef} tabIndex={-1}>
          Run {run.number} · {run.check_label}
        </h2>
        <span className={fresh ? 'provenance-chip fresh' : 'provenance-chip'}>{provenanceLabel(run, fresh)}</span>
      </div>
      {investigation.runs.length > 1 && (
        <div className="run-strip" role="group" aria-label="Runs in this investigation">
          {investigation.runs.map((candidate) => (
            <button
              key={candidate.seq}
              type="button"
              className={candidate.seq === run.seq ? 'run-chip on' : 'run-chip'}
              aria-pressed={candidate.seq === run.seq}
              onClick={() => onSelectRun(candidate.seq)}
            >
              {candidate.number} · {candidate.check_label.toLowerCase()} · {statusLabels[candidate.interpretation.status].toLowerCase()}
              {candidate.stale_reasons.length > 0 ? ' · earlier evidence' : ''}
            </button>
          ))}
        </div>
      )}
      {stale && (
        <p className="stale-note" role="note">
          <b>Earlier evidence.</b> {run.stale_reasons.join(' ')}
          {run.snapshot !== investigation.current.snapshot_label &&
            ` This observation describes ${run.snapshot}, and the code under review is now ${investigation.current.snapshot_label}.`}
        </p>
      )}
      <div className="observation-grid">
        <div className="observation-result">
          <div className="claim-line">
            <span className="claim-status">{statusLabels[interpretation.status]}</span>
            <p>
              <span className="claim-text">{investigationCase.claim}</span>
              <span className="claim-reason">{interpretation.reason}</span>
            </p>
          </div>
          <p className="mono scope-line">Scope · {interpretation.scope}</p>
          <Result investigationCase={investigationCase} run={run} />
          {expectation && <p className="note">{expectation}</p>}
        </div>
        <aside className="ran-code" aria-label="Code this run executed">
          <p className="mono">
            Code this ran · {investigationCase.function} · {run.snapshot}
          </p>
          <SourceView source={run.executed_source} language="python" label={`Code run ${run.number} executed`} />
        </aside>
      </div>
      <Provenance run={run} />
      <KeepFooter run={run} keeping={props.keeping} isNext={props.isNext} keepStatus={props.keepStatus} onKeep={props.onKeep} />
    </section>
  )
})
