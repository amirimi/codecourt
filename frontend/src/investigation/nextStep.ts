import type {Investigation} from '../types'
import {canKeep, isCurrent, observedNothing} from './describe'

export type NextTarget = 'prediction' | 'checks' | 'observation' | 'call' | 'keep' | 'kept'

export interface NextStep {
  target: NextTarget
  text: string
}

export function nextStep(investigation: Investigation): NextStep {
  const {prediction, runs, decisions} = investigation
  if (prediction === null) {
    return {target: 'prediction', text: 'Say what you expect the worker to do, or skip the prediction.'}
  }
  if (runs.length === 0) {
    return {target: 'checks', text: 'Choose a check. Each one says what it exercises before it runs.'}
  }
  const latest = runs[runs.length - 1]
  const current = runs.filter(isCurrent)
  if (current.length === 0) {
    return {target: 'checks', text: 'Your runs belong to an earlier snapshot. Run a check on this one.'}
  }
  if (isCurrent(latest) && observedNothing(latest)) {
    return {target: 'observation', text: 'The last run observed nothing about the question. Read what failed, then run again.'}
  }
  const settled = current.filter((run) => run.check === 'cancel' && run.interpretation.status !== 'unresolved')
  if (settled.length === 0) {
    return {target: 'checks', text: 'Nothing on this snapshot has cancelled the request yet. Run the check that does.'}
  }
  if (decisions.length === 0) {
    return {target: 'call', text: 'Set the observation against the requirement, then make your call.'}
  }
  const keepable = settled[settled.length - 1]
  if (canKeep(keepable)) {
    return {target: 'keep', text: 'Keep the check so the evidence outlives this page.'}
  }
  return {target: 'kept', text: 'Kept. An edit or another run starts a new line of evidence.'}
}
