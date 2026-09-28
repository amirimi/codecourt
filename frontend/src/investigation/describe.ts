import type {ClaimStatus, InvestigationRun, VersionObservation} from '../types'

const workerPhrases: Record<string, string> = {
  'still waiting': 'Still waiting',
  cancelled: 'Cancelled',
  'cancellation pending': 'Cancellation requested, not yet delivered',
  completed: 'Completed',
  'not started': 'Never started',
  failed: 'Failed',
}

export function workerPhrase(state: string) {
  return workerPhrases[state] ?? state
}

function capitalized(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function requestPhrase(version: VersionObservation) {
  switch (version.status) {
    case 'incomplete':
      return capitalized(version.reason)
    case 'error':
      return `Could not run: ${version.error}`
    case 'observed':
      if (version.request === 'cancelled') return 'Cancelled'
      if (version.request === 'raised') return `Raised ${version.error}`
      return `Returned “${version.value}”`
  }
}

export const statusLabels: Record<ClaimStatus, string> = {
  supported: 'Supported',
  contradicted: 'Contradicted',
  unresolved: 'Unresolved',
}

export function versionsSentence(run: InvestigationRun) {
  const differ = run.interpretation.versions_differ
  if (differ === null) return 'The versions cannot be compared, because at least one did not complete.'
  if (differ) return 'The two versions differ on this path.'
  return 'Both versions behave the same here, so this check does not separate them.'
}

export function observedNothing(run: InvestigationRun) {
  if (run.outcome.status === 'harness_failure') return true
  const proposed = run.outcome.versions.proposed
  return proposed.status !== 'observed' || proposed.request === 'raised'
}

export function isCurrent(run: InvestigationRun) {
  return run.stale_reasons.length === 0
}

export function canKeep(run: InvestigationRun) {
  return run.outcome.status === 'completed' && isCurrent(run) && run.kept_as === null
}

export function provenanceLabel(run: InvestigationRun, fresh: boolean) {
  const seconds = (run.duration_ms / 1000).toFixed(2)
  if (fresh) return `Fresh execution · ${seconds} s`
  const at = new Date(run.at).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})
  return `Recorded execution · ${at}`
}

export function lowerFirst(text: string) {
  return text.charAt(0).toLowerCase() + text.slice(1)
}
