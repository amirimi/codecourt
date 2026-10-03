import {requestJson} from './api'

/** A step the page saw, recorded for discovery. Recording never blocks or fails the step itself. */
export type StepKind =
  | 'visit'
  | 'case_opened'
  | 'context_opened'
  | 'outcome_viewed'
  | 'next_case'
  | 'carry_opened'
  | 'sign_in_prompted'
  | 'one_tap_shown'
  | 'one_tap_dismissed'
  | 'track_case_opened'
  | 'track_view_opened'
  | 'track_hint_opened'
  | 'track_answer_chosen'

const VISIT_KEY = 'licode.visit-recorded'

export function recordStep(kind: StepKind, subject: string | null = null, detail: Record<string, string | number | boolean> = {}) {
  void requestJson('/api/interactions', {method: 'POST', body: JSON.stringify({kind, subject, detail})}).catch(() => undefined)
}

/** One visit per browser session, so reloads and navigation inside LiCode do not count as new visits. */
export function recordVisit() {
  try {
    if (window.sessionStorage.getItem(VISIT_KEY)) return
    window.sessionStorage.setItem(VISIT_KEY, '1')
  } catch {
    return
  }
  recordStep('visit')
}
