import {requestJson} from './api'

/** A step the page saw, recorded for discovery. Recording never blocks or fails the step itself. */
export type StepKind =
  | 'visit'
  | 'sign_in_prompted'
  | 'one_tap_shown'
  | 'one_tap_dismissed'
  | 'journey_case_opened'
  | 'journey_view_opened'
  | 'journey_answer_chosen'

const VISIT_KEY = 'codecourt.visit-recorded'

export function recordStep(kind: StepKind, subject: string | null = null, detail: Record<string, string | number | boolean> = {}) {
  void requestJson('/api/interactions', {method: 'POST', body: JSON.stringify({kind, subject, detail})}).catch(() => undefined)
}

/** One visit per browser session, so reloads and navigation inside CodeCourt do not count as new visits. */
export function recordVisit() {
  try {
    if (window.sessionStorage.getItem(VISIT_KEY)) return
    window.sessionStorage.setItem(VISIT_KEY, '1')
  } catch {
    return
  }
  recordStep('visit')
}
