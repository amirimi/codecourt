import {useEffect, useRef, useState} from 'react'
import {ApiError, requestJson, useApi} from '../api'
import type {InvestigationCommand, WorkbenchResponse} from '../types'

export type CommandResult =
  | {ok: true; applied: boolean; response: WorkbenchResponse}
  | {ok: false; applied: boolean; stale: boolean; message: string}

export interface Conflict {
  message: string
  reasons: string[]
  workbench: WorkbenchResponse
}

interface Visit {
  key: string
  number: number
}

interface Scoped<T> {
  visit: number
  value: T
}

export function workbenchUrl(caseKey: string, investigationId: string | null) {
  if (investigationId) return `/api/investigations/${investigationId}`
  return `/api/cases/${caseKey}/investigation`
}

function staleDetail(payload: unknown): Conflict | null {
  if (typeof payload !== 'object' || payload === null || !('detail' in payload)) return null
  const detail = payload.detail
  if (typeof detail !== 'object' || detail === null || !('code' in detail) || detail.code !== 'stale_view') return null
  if (!('workbench' in detail) || !('reasons' in detail) || !('message' in detail)) return null
  return {
    message: String(detail.message),
    reasons: Array.isArray(detail.reasons) ? detail.reasons.map(String) : [],
    workbench: detail.workbench as WorkbenchResponse,
  }
}

/**
 * One investigation as the page shows it. Every request belongs to the visit that sent it, where a visit starts
 * whenever the requested investigation changes, including a return to one seen before. A response for an
 * earlier visit never changes what is shown. If it concerns the investigation shown now, the page refetches.
 */
export function useInvestigation(caseKey: string, investigationId: string | null) {
  const key = workbenchUrl(caseKey, investigationId)
  const visitRef = useRef<Visit>({key, number: 0})
  if (visitRef.current.key !== key) visitRef.current = {key, number: visitRef.current.number + 1}
  const visit = visitRef.current.number

  const [refresh, setRefresh] = useState(0)
  const {data, error, loading, setData} = useApi<WorkbenchResponse>(key, refresh)
  const [pending, setPending] = useState<Scoped<InvestigationCommand> | null>(null)
  const [fresh, setFresh] = useState<Scoped<Set<string>>>({visit, value: new Set()})
  const [conflict, setConflict] = useState<Scoped<Conflict> | null>(null)

  const belongs =
    data !== null && data.case.key === caseKey && (investigationId === null || data.investigation.id === investigationId)
  const shown = belongs ? data : null
  const shownRef = useRef<WorkbenchResponse | null>(shown)
  shownRef.current = shown

  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  function current(sentVisit: number) {
    return mounted.current && visitRef.current.number === sentVisit
  }

  function accept(sentVisit: number, response: WorkbenchResponse) {
    const now = shownRef.current
    if (!current(sentVisit)) {
      if (now && now.investigation.id === response.investigation.id) setRefresh((value) => value + 1)
      return false
    }
    if (now && now.investigation.id === response.investigation.id && now.investigation.last_seq > response.investigation.last_seq) {
      return false
    }
    setData(response)
    return true
  }

  async function send(command: InvestigationCommand): Promise<CommandResult> {
    const seen = shown
    if (!seen || (pending && pending.visit === visit)) {
      return {ok: false, applied: true, stale: false, message: 'Another action is still in progress.'}
    }
    const sentVisit = visit
    setPending({visit: sentVisit, value: command})
    setConflict(null)
    try {
      const response = await requestJson<WorkbenchResponse>(`/api/investigations/${seen.investigation.id}/commands`, {
        method: 'POST',
        body: JSON.stringify({...command, view: seen.investigation.view}),
      })
      const applied = accept(sentVisit, response)
      const event = response.event
      if (applied && event?.kind === 'ran') {
        setFresh((previous) => {
          const ids = new Set(previous.visit === sentVisit ? previous.value : [])
          ids.add(event.id)
          return {visit: sentVisit, value: ids}
        })
      }
      return {ok: true, applied, response}
    } catch (caught) {
      const applied = current(sentVisit)
      if (caught instanceof ApiError) {
        const stale = staleDetail(caught.payload)
        if (stale && applied) setConflict({visit: sentVisit, value: stale})
        return {ok: false, applied, stale: stale !== null, message: caught.message}
      }
      return {ok: false, applied, stale: false, message: 'The request did not reach LiCode. Check the connection and try again.'}
    } finally {
      setPending((previous) => (previous && previous.visit === sentVisit ? null : previous))
    }
  }

  async function startOver(): Promise<CommandResult> {
    const seen = shown
    if (!seen || (pending && pending.visit === visit)) {
      return {ok: false, applied: true, stale: false, message: 'Another action is still in progress.'}
    }
    const sentVisit = visit
    try {
      const response = await requestJson<WorkbenchResponse>(`/api/cases/${seen.case.key}/investigations`, {method: 'POST'})
      return {ok: true, applied: current(sentVisit), response}
    } catch (caught) {
      const message = caught instanceof ApiError ? caught.message : 'The request did not reach LiCode.'
      return {ok: false, applied: current(sentVisit), stale: false, message}
    }
  }

  function showCurrent() {
    if (!conflict || conflict.visit !== visit) return
    setData(conflict.value.workbench)
    setConflict(null)
  }

  return {
    data: shown,
    error,
    loading: loading || (shown === null && error === null),
    pending: pending && pending.visit === visit ? pending.value : null,
    freshRuns: fresh.visit === visit ? fresh.value : new Set<string>(),
    conflict: conflict && conflict.visit === visit ? conflict.value : null,
    send,
    startOver,
    showCurrent,
  }
}
