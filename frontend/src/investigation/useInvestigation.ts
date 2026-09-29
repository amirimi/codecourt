import {useEffect, useRef, useState} from 'react'
import {useMutation, useQuery} from '@tanstack/react-query'
import {ApiError, IdentityChanged, privateKey, requestJson} from '../api'
import {useOwner} from '../identity/owner'
import type {InvestigationCommand, WorkbenchResponse} from '../types'

export type CommandResult =
  | {ok: true; applied: boolean; response: WorkbenchResponse}
  | {ok: false; applied: boolean; stale: boolean; message: string}

export interface Conflict {
  message: string
  reasons: string[]
  workbench: WorkbenchResponse
}

interface Target {
  ownerRef: string | null
  caseKey: string
  investigationId: string | null
}

interface Visit {
  key: string
  number: number
  target: Target
}

interface Request {
  visit: number
  ticket: number
}

interface Scoped<T> {
  visit: number
  value: T
}

interface Admitted {
  ticket: number
  ownerRef: string | null
  response: WorkbenchResponse
}

interface Loaded {
  request: Request
  response: WorkbenchResponse
}

interface CommandCall {
  investigationId: string
  body: InvestigationCommand & {view: WorkbenchResponse['investigation']['view']}
}

interface HeldConflict {
  request: Request
  value: Conflict
}

export function workbenchUrl(caseKey: string, investigationId: string | null) {
  if (investigationId) return `/api/investigations/${investigationId}`
  return `/api/cases/${caseKey}/investigation`
}

function describes(target: Target, response: WorkbenchResponse) {
  if (response.case.key !== target.caseKey) return false
  return target.investigationId === null || response.investigation.id === target.investigationId
}

function olderThan(shown: Admitted | null, target: Target, response: WorkbenchResponse) {
  if (shown === null || shown.ownerRef !== target.ownerRef) return false
  if (shown.response.investigation.id !== response.investigation.id) return false
  return shown.response.investigation.last_seq > response.investigation.last_seq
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
 * One investigation as the page shows it. A visit starts whenever the owner or the requested investigation changes,
 * including a return to one seen before, and every request, load or command, belongs to the visit that sent it and
 * takes a ticket in the order it was issued. Loads are TanStack queries keyed by owner, visit and refresh, and
 * commands are mutations that never retry. Every response still reaches the page through `admit`, which accepts it
 * only while its visit is current, only if it describes the requested investigation, and only if its event
 * sequence is not older than what is shown. A load's error is shown only while no response issued after that load
 * has been admitted. A command result from an earlier visit never changes what is shown. If it concerns the
 * investigation requested now, the page reloads it.
 */
export function useInvestigation(caseKey: string, investigationId: string | null) {
  const ownerRef = useOwner()
  const url = workbenchUrl(caseKey, investigationId)
  const key = `${ownerRef}|${url}`
  const visitRef = useRef<Visit>({key, number: 0, target: {ownerRef, caseKey, investigationId}})
  if (visitRef.current.key !== key) {
    visitRef.current = {key, number: visitRef.current.number + 1, target: {ownerRef, caseKey, investigationId}}
  }
  const visit = visitRef.current.number
  const target = visitRef.current.target

  const tickets = useRef(0)
  const admittedRef = useRef<Admitted | null>(null)
  const lastLoad = useRef<Request | null>(null)
  const [admitted, setAdmitted] = useState<Admitted | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [pending, setPending] = useState<Scoped<InvestigationCommand> | null>(null)
  const [fresh, setFresh] = useState<Scoped<Set<string>>>({visit, value: new Set()})
  const [conflict, setConflict] = useState<HeldConflict | null>(null)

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

  function issue(forVisit: number): Request {
    tickets.current += 1
    return {visit: forVisit, ticket: tickets.current}
  }

  function admit(request: Request, response: WorkbenchResponse) {
    if (!current(request.visit) || !describes(visitRef.current.target, response)) return false
    const target = visitRef.current.target
    if (olderThan(admittedRef.current, target, response)) return false
    admittedRef.current = {ticket: request.ticket, ownerRef: target.ownerRef, response}
    setAdmitted(admittedRef.current)
    return true
  }

  function rediscover(response: WorkbenchResponse) {
    if (mounted.current && describes(visitRef.current.target, response)) setRefresh((value) => value + 1)
  }

  const load = useQuery({
    queryKey: privateKey(ownerRef, 'workbench', url, visit, refresh),
    queryFn: async ({signal}): Promise<Loaded> => {
      const request = issue(visit)
      lastLoad.current = request
      return {request, response: await requestJson<WorkbenchResponse>(url, {signal})}
    },
    enabled: ownerRef !== null,
    staleTime: Infinity,
    gcTime: 0,
  })
  const loaded = load.data

  useEffect(() => {
    if (loaded) admit(loaded.request, loaded.response)
  }, [loaded])

  const command = useMutation({
    mutationFn: ({investigationId: target, body}: CommandCall) =>
      requestJson<WorkbenchResponse>(`/api/investigations/${target}/commands`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
  })
  const restart = useMutation({
    mutationFn: (targetCase: string) =>
      requestJson<WorkbenchResponse>(`/api/cases/${targetCase}/investigations`, {method: 'POST'}),
  })

  let shown: WorkbenchResponse | null = null
  if (admitted !== null && admitted.ownerRef === ownerRef && describes(target, admitted.response)) {
    shown = admitted.response
  }
  let pendingLoad: Request | null = null
  if (lastLoad.current !== null && lastLoad.current.visit === visit) pendingLoad = lastLoad.current
  const superseded = pendingLoad !== null && shown !== null && admitted !== null && admitted.ticket > pendingLoad.ticket
  let error: Error | null = null
  if (!superseded) error = load.error
  const loadPending = load.isFetching && !superseded

  async function send(instruction: InvestigationCommand): Promise<CommandResult> {
    const seen = shown
    if (!seen || (pending && pending.visit === visit)) {
      return {ok: false, applied: true, stale: false, message: 'Another action is still in progress.'}
    }
    const request = issue(visit)
    setPending({visit: request.visit, value: instruction})
    setConflict(null)
    try {
      const response = await command.mutateAsync({
        investigationId: seen.investigation.id,
        body: {...instruction, view: seen.investigation.view},
      })
      if (!current(request.visit)) {
        rediscover(response)
        return {ok: true, applied: false, response}
      }
      admit(request, response)
      const event = response.event
      if (event?.kind === 'ran') {
        setFresh((previous) => {
          const ids = new Set(previous.visit === request.visit ? previous.value : [])
          ids.add(event.id)
          return {visit: request.visit, value: ids}
        })
      }
      return {ok: true, applied: true, response}
    } catch (caught) {
      const applied = current(request.visit)
      if (caught instanceof IdentityChanged) return {ok: false, applied: false, stale: false, message: caught.message}
      if (caught instanceof ApiError) {
        const stale = staleDetail(caught.payload)
        if (stale && applied) setConflict({request, value: stale})
        return {ok: false, applied, stale: stale !== null, message: caught.message}
      }
      return {ok: false, applied, stale: false, message: 'The request did not reach LiCode. Check the connection and try again.'}
    } finally {
      setPending((previous) => (previous && previous.visit === request.visit ? null : previous))
    }
  }

  async function startOver(): Promise<CommandResult> {
    const seen = shown
    if (!seen || (pending && pending.visit === visit)) {
      return {ok: false, applied: true, stale: false, message: 'Another action is still in progress.'}
    }
    const sentVisit = visit
    try {
      const response = await restart.mutateAsync(seen.case.key)
      return {ok: true, applied: current(sentVisit), response}
    } catch (caught) {
      const message = caught instanceof ApiError ? caught.message : 'The request did not reach LiCode.'
      return {ok: false, applied: current(sentVisit), stale: false, message}
    }
  }

  function showCurrent() {
    if (!conflict || conflict.request.visit !== visit) return
    admit(conflict.request, conflict.value.workbench)
    setConflict(null)
  }

  return {
    data: shown,
    error,
    loading: loadPending || (shown === null && error === null),
    pending: pending && pending.visit === visit ? pending.value : null,
    freshRuns: fresh.visit === visit ? fresh.value : new Set<string>(),
    conflict: conflict && conflict.request.visit === visit ? conflict.value : null,
    send,
    startOver,
    showCurrent,
  }
}
