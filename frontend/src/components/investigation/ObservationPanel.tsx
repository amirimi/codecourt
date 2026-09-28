import {forwardRef} from 'react'
import {Button, Stack} from '@primer/react'
import {BookmarkIcon} from '@primer/octicons-react'
import {InternalLink} from '../InternalLink'
import {canKeep, lowerFirst, observedNothing, provenanceLabel, requestPhrase, statusLabels, versionsSentence} from '../../investigation/describe'
import {ObservationTable} from './ObservationTable'
import type {Investigation, InvestigationCase, InvestigationRun, PredictionRecord, VersionObservation} from '../../types'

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

function Comparison({investigationCase, run}: {investigationCase: InvestigationCase; run: InvestigationRun}) {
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
      versions={run.outcome.versions}
      snapshotShort={run.snapshot_short}
      edited={run.edited}
      sentence={`${versionsSentence(run)} The comparison is ${lowerFirst(investigationCase.comparison_label)}`}
    />
  )
}

function expectationLine(prediction: PredictionRecord | null) {
  if (prediction === null) return null
  if (prediction.skipped) return 'You skipped the prediction, so there is no earlier expectation to set this against.'
  const confidence = prediction.confidence_label ? ` · ${prediction.confidence_label}` : ''
  return `You expected, before any evidence: ${prediction.label}${confidence}.`
}

function VersionTrace({name, version}: {name: string; version: VersionObservation}) {
  if (version.status !== 'observed') {
    return (
      <div>
        <p className="trace-name">{name}</p>
        <p className="note">{requestPhrase(version)}</p>
      </div>
    )
  }
  return (
    <div>
      <p className="trace-name">{name}</p>
      <ol className="trace">
        {version.trace_before_cleanup.map((entry, index) => (
          <li key={index}>{entry}</li>
        ))}
      </ol>
      <p className="note">
        {version.tasks_alive_before_cleanup} {version.tasks_alive_before_cleanup === 1 ? 'task' : 'tasks'} still alive before
        cleanup · cleanup cancelled {version.cleanup.tasks_cancelled}, {version.cleanup.tasks_still_pending} left pending
      </p>
    </div>
  )
}

function Provenance({run}: {run: InvestigationRun}) {
  const limits = run.limits
  return (
    <details className="provenance-details">
      <summary>Provenance and trace</summary>
      <dl className="facts">
        <dt>Command</dt>
        <dd className="mono">{run.command}</dd>
        <dt>Limits</dt>
        <dd>
          {limits.wall_clock_seconds} s wall clock, {limits.cpu_seconds} s CPU,{' '}
          {Math.round((limits.memory_bytes ?? 0) / 1024 / 1024)} MiB memory
        </dd>
        <dt>Environment</dt>
        <dd>{run.environment_label}</dd>
        <dt>Snapshot</dt>
        <dd className="mono">{run.snapshot_short}</dd>
        <dt>Duration</dt>
        <dd>{run.duration_ms} ms</dd>
      </dl>
      {run.outcome.status === 'completed' ? (
        <div className="trace-grid">
          <VersionTrace name="Proposed" version={run.outcome.versions.proposed} />
          <VersionTrace name="Comparison" version={run.outcome.versions.comparison} />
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
    return <p className="note">Evidence from an earlier snapshot can be read here but not kept. Run the check again to keep it.</p>
  }
  if (!canKeep(run)) return <p className="note">A harness failure observed nothing, so there is nothing to keep.</p>
  return (
    <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap" className={isNext ? 'keep-row is-next' : 'keep-row'}>
      <Button size="small" variant={isNext ? 'primary' : 'default'} leadingVisual={BookmarkIcon} loading={keeping} onClick={() => onKeep(run.seq)} id="keep-button">
        Keep this check
      </Button>
      <span className="note">
        Saves the claim, code, test, command, environment, observation and its limits, reproducible later.
      </span>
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
        <p className="note">No check has run yet. Each observation appears here, beside the code it came from.</p>
      </section>
    )
  }
  const stale = run.stale_reasons.length > 0
  const {interpretation} = run
  return (
    <section className={props.isNext && observedNothing(run) ? 'observation is-next' : 'observation'} id="observation" aria-labelledby="observation-heading">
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
              {candidate.number} · {candidate.check === 'cancel' ? 'cancel' : 'normal'} · {statusLabels[candidate.interpretation.status].toLowerCase()}
              {candidate.stale_reasons.length > 0 ? ' · earlier snapshot' : ''}
            </button>
          ))}
        </div>
      )}
      {stale && (
        <p className="stale-note" role="note">
          <b>Earlier snapshot.</b> {run.stale_reasons.join(' ')} This observation describes snapshot {run.snapshot_short}, and
          the code under review is now {investigation.current.snapshot_short}.
        </p>
      )}
      <div className="claim-line">
        <span className="claim-status">{statusLabels[interpretation.status]}</span>
        <p>
          <span className="claim-text">{investigationCase.claim}</span>
          <span className="claim-reason">{interpretation.reason}</span>
        </p>
      </div>
      <p className="mono scope-line">Scope · {interpretation.scope}</p>
      <Comparison investigationCase={investigationCase} run={run} />
      {expectationLine(investigation.prediction) && <p className="note">{expectationLine(investigation.prediction)}</p>}
      <Provenance run={run} />
      <KeepFooter run={run} keeping={props.keeping} isNext={props.isNext} keepStatus={props.keepStatus} onKeep={props.onKeep} />
    </section>
  )
})
