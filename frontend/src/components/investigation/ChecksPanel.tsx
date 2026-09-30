import {useState} from 'react'
import {Button, Stack} from '@primer/react'
import {PlayIcon, StopIcon} from '@primer/octicons-react'
import {isCurrent, statusLabels} from '../../investigation/describe'
import type {RuntimeState} from '../../runtime/controller'
import type {Investigation, InvestigationCase, InvestigationRun} from '../../types'
import {RuntimeStatus, runtimeReady} from './RuntimeStatus'

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
  running: string | null
  disabled: boolean
  runtime: RuntimeState
  isNext: boolean
  status: string
  onRun: (check: string) => void
  onStop: () => void
  onRetry: () => void
  onSkipAndRun: (check: string) => void
  onPredictFirst: () => void
  onSelectRun: (seq: number) => void
}

function latestCurrent(runs: InvestigationRun[], check: string) {
  return runs.filter((run) => run.check === check && isCurrent(run)).at(-1) ?? null
}

export function ChecksPanel({
  investigationCase,
  investigation,
  running,
  disabled,
  runtime,
  isNext,
  status,
  onRun,
  onStop,
  onRetry,
  onSkipAndRun,
  onPredictFirst,
  onSelectRun,
}: Props) {
  const [confirming, setConfirming] = useState<string | null>(null)
  const needsPrediction = investigation.prediction === null
  const ready = runtimeReady(runtime)

  function run(check: string) {
    if (needsPrediction) {
      setConfirming(check)
      return
    }
    onRun(check)
  }

  return (
    <section className={isNext ? 'checks is-next' : 'checks'} id="checks" tabIndex={-1} aria-labelledby="checks-heading">
      <Stack gap="condensed">
        <h2 className="rail-heading" id="checks-heading">
          Choose evidence · runs <span className="lowercase">{investigation.current.snapshot_label}</span> and the
          comparison in your browser
        </h2>
        <RuntimeStatus state={runtime} onRetry={onRetry} />
        <ul className="check-list">
          {investigationCase.checks.map((check) => {
            const last = latestCurrent(investigation.runs, check.key)
            return (
              <li key={check.key} className="check-row">
                <div>
                  <p className="check-label">{check.label}</p>
                  <p className="note">{check.exercises}</p>
                  <p className="mono check-last">
                    {last ? (
                      <button type="button" className="link-button" onClick={() => onSelectRun(last.seq)}>
                        Run {last.number} · {statusLabels[last.interpretation.status].toLowerCase()}
                      </button>
                    ) : (
                      'Not run on this snapshot'
                    )}
                  </p>
                </div>
                {running === check.key ? (
                  <Button size="small" variant="danger" leadingVisual={StopIcon} aria-label={`Stop ${check.label}`} onClick={onStop}>
                    Stop
                  </Button>
                ) : (
                  <Button
                    size="small"
                    leadingVisual={PlayIcon}
                    disabled={!ready || disabled}
                    aria-label={`Run ${check.label}`}
                    onClick={() => run(check.key)}
                  >
                    Run
                  </Button>
                )}
              </li>
            )
          })}
        </ul>
        {confirming && (
          <div className="inline-confirm" role="group" aria-label="Run without a prediction">
            <p className="note">
              No prediction is recorded. Running now records a skip, and the prediction closes once evidence exists.
            </p>
            <Stack direction="horizontal" gap="condensed" wrap="wrap">
              <Button
                size="small"
                variant="primary"
                onClick={() => {
                  onSkipAndRun(confirming)
                  setConfirming(null)
                }}
              >
                Skip and run
              </Button>
              <Button
                size="small"
                variant="invisible"
                onClick={() => {
                  setConfirming(null)
                  onPredictFirst()
                }}
              >
                Predict first
              </Button>
            </Stack>
          </div>
        )}
        <p className="form-status" role="status">
          {status}
        </p>
      </Stack>
    </section>
  )
}
