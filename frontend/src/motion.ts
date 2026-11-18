/**
 * The one motion on a challenge: submitting a call plays a brief submission, about 600 ms, before the comparison
 * appears. Nothing moves for a reader who asks for reduced motion, and reopening a finished challenge plays nothing.
 */

export const SUBMIT_MS = 600

export function reducedMotion() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
}

/** How long the submission plays before the comparison replaces it. */
export function submissionPause() {
  if (reducedMotion()) return Promise.resolve()
  return new Promise<void>((resolve) => window.setTimeout(resolve, SUBMIT_MS))
}
