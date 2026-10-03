import type {CitedLine, Decision} from '../types'

/**
 * What someone prepared before submitting, kept in this browser so it survives sign-in. Signing in replaces the
 * owner, which remounts every screen, and the redirect to Google leaves the page entirely. The answer is written as
 * it changes and removed once it is submitted.
 */

export interface PreparedAnswer {
  decision: Decision | null
  reason: string
  confidence: number | null
  selectedLines: CitedLine[]
  openedContexts: string[]
  elapsedMs: number
}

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

function isCitedLine(value: unknown): value is CitedLine {
  if (typeof value !== 'object' || value === null) return false
  const line = value as Record<string, unknown>
  return typeof line.path === 'string' && (line.side === 'old' || line.side === 'new') && typeof line.line === 'number'
}

const answerKey = (slug: string) => `licode.prepared.${slug}`
const callKey = (investigationId: string) => `licode.prepared-call.${investigationId}`

export function loadPrepared(slug: string): PreparedAnswer | null {
  const value = read(answerKey(slug))
  if (typeof value !== 'object' || value === null) return null
  const answer = value as Record<string, unknown>
  if (!isDecision(answer.decision) || typeof answer.reason !== 'string') return null
  if (answer.confidence !== null && typeof answer.confidence !== 'number') return null
  if (!Array.isArray(answer.selectedLines) || !answer.selectedLines.every(isCitedLine)) return null
  if (!Array.isArray(answer.openedContexts) || !answer.openedContexts.every((key) => typeof key === 'string')) return null
  if (typeof answer.elapsedMs !== 'number') return null
  return {
    decision: answer.decision,
    reason: answer.reason,
    confidence: answer.confidence,
    selectedLines: answer.selectedLines,
    openedContexts: answer.openedContexts,
    elapsedMs: answer.elapsedMs,
  }
}

export function savePrepared(slug: string, answer: PreparedAnswer) {
  write(answerKey(slug), answer)
}

export function clearPrepared(slug: string) {
  remove(answerKey(slug))
}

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

export interface PreparedTrackAnswer {
  answer: string | null
  hintOpen: boolean
  openedViews: string[]
  elapsedMs: number
}

const trackKey = (caseKey: string) => `licode.prepared-track.${caseKey}`

export function loadPreparedTrack(caseKey: string): PreparedTrackAnswer | null {
  const value = read(trackKey(caseKey))
  if (typeof value !== 'object' || value === null) return null
  const prepared = value as Record<string, unknown>
  if (prepared.answer !== null && typeof prepared.answer !== 'string') return null
  if (typeof prepared.hintOpen !== 'boolean' || typeof prepared.elapsedMs !== 'number') return null
  if (!Array.isArray(prepared.openedViews) || !prepared.openedViews.every((key) => typeof key === 'string')) return null
  return {
    answer: prepared.answer,
    hintOpen: prepared.hintOpen,
    openedViews: prepared.openedViews,
    elapsedMs: prepared.elapsedMs,
  }
}

export function savePreparedTrack(caseKey: string, prepared: PreparedTrackAnswer) {
  write(trackKey(caseKey), prepared)
}

export function clearPreparedTrack(caseKey: string) {
  remove(trackKey(caseKey))
}
