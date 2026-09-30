import type {ClaimStatus, InvestigationRun} from '../types'

export const statusLabels: Record<ClaimStatus, string> = {
  supported: 'Supported',
  contradicted: 'Contradicted',
  unresolved: 'Unresolved',
}

export function versionsSentence(run: InvestigationRun) {
  const differ = run.interpretation.versions_differ
  if (differ === null) return 'The versions cannot be compared, because at least one did not complete.'
  if (differ) return 'The two versions differ on what the question asks.'
  return 'Both versions behave the same on what the question asks, so this check does not separate them.'
}

export function observedNothing(run: InvestigationRun) {
  if (run.outcome.status === 'harness_failure') return true
  if (run.outcome.versions.proposed.status !== 'observed') return true
  return run.settles && run.interpretation.status === 'unresolved'
}

export function isCurrent(run: InvestigationRun) {
  return run.stale_reasons.length === 0
}

export function canKeep(run: InvestigationRun) {
  return run.outcome.status === 'completed' && isCurrent(run) && run.kept_as === null
}

export function settledOnCurrent(runs: InvestigationRun[]) {
  return runs.filter((run) => isCurrent(run) && run.interpretation.status !== 'unresolved')
}

export function provenanceLabel(run: InvestigationRun, fresh: boolean) {
  const seconds = (run.duration_ms / 1000).toFixed(2)
  if (fresh) return `${run.execution.label} · fresh · ${seconds} s`
  const at = new Date(run.at).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})
  return `${run.execution.label} · recorded ${at}`
}

export function lowerFirst(text: string) {
  return text.charAt(0).toLowerCase() + text.slice(1)
}
