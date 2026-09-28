import type {Investigation, InvestigationCase} from '../types'
import {canKeep, isCurrent, observedNothing, settledOnCurrent} from './describe'

export type NextTarget = 'prediction' | 'checks' | 'observation' | 'call' | 'kept'

export type NextAction =
  | {kind: 'keep'; run: number; label: string}
  | {kind: 'reaffirm'; label: string}

export interface NextStep {
  target: NextTarget
  text: string
  action: NextAction | null
}

export function nextStep(investigation: Investigation, investigationCase: InvestigationCase): NextStep {
  const {prediction, runs, decisions, call} = investigation
  if (prediction === null) {
    return {target: 'prediction', text: 'Answer the question before any check runs, or skip the prediction.', action: null}
  }
  if (runs.length === 0) {
    return {target: 'checks', text: 'Choose a check. Each one says what it exercises before it runs.', action: null}
  }
  const latest = runs[runs.length - 1]
  if (!runs.some(isCurrent)) {
    return {target: 'checks', text: 'Your runs belong to earlier code. Run a check on this snapshot.', action: null}
  }
  if (isCurrent(latest) && observedNothing(latest)) {
    return {target: 'observation', text: 'The last run observed nothing about the question. Read what failed, then run again.', action: null}
  }
  const settled = settledOnCurrent(runs)
  if (settled.length === 0) {
    return {target: 'checks', text: 'No run on this code has settled the question yet. Choose a check that could.', action: null}
  }
  if (call.status === 'needs_reaffirmation') {
    const last = decisions[decisions.length - 1]
    return {
      target: 'call',
      text: `Your ${last.label} call covers earlier code. Reaffirm it for this snapshot or choose again.`,
      action: {kind: 'reaffirm', label: `Reaffirm ${last.label}`},
    }
  }
  if (call.status === 'none') {
    return {
      target: 'call',
      text: `Set the observation against ${investigationCase.requirement.id}, then make your call.`,
      action: null,
    }
  }
  const keepable = settled[settled.length - 1]
  if (canKeep(keepable)) {
    return {
      target: 'observation',
      text: 'Keep the check so the evidence outlives this page.',
      action: {kind: 'keep', run: keepable.seq, label: `Keep run ${keepable.number}`},
    }
  }
  return {target: 'kept', text: 'Evidence kept for this code. An edit or another run starts a new line of evidence.', action: null}
}
