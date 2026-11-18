import type {Decision} from '../types'

/**
 * What someone prepared before submitting a call, kept in this browser so it survives sign-in. Signing in replaces the
 * owner, which remounts every screen, and the redirect to Google leaves the page entirely. The answer is written as
 * it changes and removed once it is submitted.
 */

export interface PreparedCall {
  decision: Decision | null
  note: string
}

const DECISIONS: Array<Decision | null> = ['merge', 'request_changes', 'need_context', null]

function read(key: string): unknown {
  try {
    const raw = window.localStorage.getItem(key)
    if (raw === null) return null
    return JSON.parse(raw)
  } catch {
    return null
  }
}

function write(key: string, value: unknown) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value))
  } catch {
    return
  }
}

function remove(key: string) {
  try {
    window.localStorage.removeItem(key)
  } catch {
    return
  }
}

function isDecision(value: unknown): value is Decision | null {
  return DECISIONS.includes(value as Decision | null)
}

const callKey = (investigationId: string) => `licode.prepared-call.${investigationId}`

export function loadPreparedCall(investigationId: string): PreparedCall | null {
  const value = read(callKey(investigationId))
  if (typeof value !== 'object' || value === null) return null
  const call = value as Record<string, unknown>
  if (!isDecision(call.decision) || typeof call.note !== 'string') return null
  return {decision: call.decision, note: call.note}
}

export function savePreparedCall(investigationId: string, call: PreparedCall) {
  write(callKey(investigationId), call)
}

export function clearPreparedCall(investigationId: string) {
  remove(callKey(investigationId))
}

export interface PreparedJourneyCall {
  direction: string | null
  note: string
  openedViews: string[]
  elapsedMs: number
}

const journeyKey = (caseKey: string) => `licode.prepared-journey.${caseKey}`

export function loadPreparedJourney(caseKey: string): PreparedJourneyCall | null {
  const value = read(journeyKey(caseKey))
  if (typeof value !== 'object' || value === null) return null
  const prepared = value as Record<string, unknown>
  if (prepared.direction !== null && typeof prepared.direction !== 'string') return null
  if (typeof prepared.note !== 'string' || typeof prepared.elapsedMs !== 'number') return null
  if (!Array.isArray(prepared.openedViews) || !prepared.openedViews.every((key) => typeof key === 'string')) return null
  return {
    direction: prepared.direction,
    note: prepared.note,
    openedViews: prepared.openedViews,
    elapsedMs: prepared.elapsedMs,
  }
}

export function savePreparedJourney(caseKey: string, prepared: PreparedJourneyCall) {
  write(journeyKey(caseKey), prepared)
}

export function clearPreparedJourney(caseKey: string) {
  remove(journeyKey(caseKey))
}
