import {useState} from 'react'
import {ApiError, requestJson, useApi} from '../api'
import type {InvestigationCommand, WorkbenchResponse} from '../types'

export type CommandResult = {ok: true; response: WorkbenchResponse} | {ok: false; message: string}

export function workbenchUrl(caseKey: string, investigationId: string | null) {
  if (investigationId) return `/api/investigations/${investigationId}`
  return `/api/cases/${caseKey}/investigation`
}

export function useInvestigation(caseKey: string, investigationId: string | null) {
  const {data, error, loading, setData} = useApi<WorkbenchResponse>(workbenchUrl(caseKey, investigationId))
  const [pending, setPending] = useState<InvestigationCommand | null>(null)
  const [freshRuns, setFreshRuns] = useState<Set<number>>(new Set())

  async function send(command: InvestigationCommand): Promise<CommandResult> {
    if (!data || pending) return {ok: false, message: 'Another action is still in progress.'}
    setPending(command)
    try {
      const response = await requestJson<WorkbenchResponse>(`/api/investigations/${data.investigation.id}/commands`, {
        method: 'POST',
        body: JSON.stringify(command),
      })
      if (response.event?.kind === 'ran') {
        const seq = response.event.seq
        setFreshRuns((current) => new Set(current).add(seq))
      }
      setData(response)
      return {ok: true, response}
    } catch (caught) {
      if (caught instanceof ApiError) return {ok: false, message: caught.message}
      return {ok: false, message: 'The request did not reach LiCode. Check the connection and try again.'}
    } finally {
      setPending(null)
    }
  }

  async function startOver(): Promise<CommandResult> {
    if (!data || pending) return {ok: false, message: 'Another action is still in progress.'}
    try {
      const response = await requestJson<WorkbenchResponse>(`/api/cases/${data.case.key}/investigations`, {method: 'POST'})
      setFreshRuns(new Set())
      setData(response)
      return {ok: true, response}
    } catch (caught) {
      if (caught instanceof ApiError) return {ok: false, message: caught.message}
      return {ok: false, message: 'The request did not reach LiCode.'}
    }
  }

  return {data, error, loading, pending, freshRuns, send, startOver}
}
