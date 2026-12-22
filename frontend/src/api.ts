import {useQuery, useQueryClient} from '@tanstack/react-query'
import {useOwner} from './identity/owner'

export class ApiError extends Error {
  status: number
  payload: unknown

  constructor(status: number, message: string, payload: unknown) {
    super(message)
    this.status = status
    this.payload = payload
  }
}

/** The response was served for an owner other than the one this page shows, so it is discarded unread. */
export class IdentityChanged extends Error {
  constructor() {
    super('You signed in or out in another tab. This page now shows the current account.')
    this.name = 'IdentityChanged'
  }
}

export type Drift = 'owner_changed' | 'session_ended'

interface Session {
  ownerRef: string | null
  csrfToken: string | null
}

const OWNER_HEADER = 'X-CodeCourt-Owner'
const TIMEZONE_HEADER = 'X-CodeCourt-Timezone'
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])
const session: Session = {ownerRef: null, csrfToken: null}
const driftListeners = new Set<(drift: Drift) => void>()

/** Called by the identity provider whenever `/api/me` answers. Nothing else writes the session. */
export function adoptSession(ownerRef: string, csrfToken: string) {
  session.ownerRef = ownerRef
  session.csrfToken = csrfToken
}

export function currentOwner() {
  return session.ownerRef
}

export function onDrift(listener: (drift: Drift) => void) {
  driftListeners.add(listener)
  return () => {
    driftListeners.delete(listener)
  }
}

function drifted(drift: Drift) {
  for (const listener of driftListeners) listener(drift)
}

function detailMessage(payload: unknown, status: number) {
  if (typeof payload === 'object' && payload !== null && 'detail' in payload) {
    const detail = payload.detail
    if (typeof detail === 'string') return detail
    if (typeof detail === 'object' && detail !== null && 'message' in detail && typeof detail.message === 'string') {
      return detail.message
    }
  }
  return `Request failed (${status})`
}

function sessionEnded(payload: unknown) {
  if (typeof payload !== 'object' || payload === null || !('detail' in payload)) return false
  const detail = payload.detail
  return typeof detail === 'object' && detail !== null && 'code' in detail && detail.code === 'session_ended'
}

/**
 * Every API call. Each carries the browser's timezone, so the server counts days as the learner lives them. Unsafe
 * methods carry this session's CSRF token. A response labelled with an owner other than
 * the one on screen, when it was sent or when it arrives, is discarded and reported, so a late response from one
 * account can never reach a page showing another.
 */
function learnerTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone
  } catch {
    return null
  }
}

export async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const sentFor = session.ownerRef
  const headers = new Headers(init?.headers)
  const timezone = learnerTimezone()
  if (timezone) headers.set(TIMEZONE_HEADER, timezone)
  if (init?.body) headers.set('Content-Type', 'application/json')
  if (UNSAFE_METHODS.has((init?.method ?? 'GET').toUpperCase()) && session.csrfToken) {
    headers.set('X-CSRF-Token', session.csrfToken)
  }
  const response = await fetch(url, {...init, credentials: 'same-origin', headers})
  const servedFor = response.headers.get(OWNER_HEADER)
  if (servedFor !== null && (servedFor !== sentFor || servedFor !== session.ownerRef)) {
    void response.body?.cancel()
    drifted('owner_changed')
    throw new IdentityChanged()
  }
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && sessionEnded(payload)) drifted('session_ended')
    throw new ApiError(response.status, detailMessage(payload, response.status), payload)
  }
  return payload as T
}

/** Identity requests establish the session, so they skip the owner check that every other request makes. */
export async function requestIdentity<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  if (init?.body) headers.set('Content-Type', 'application/json')
  if (session.csrfToken) headers.set('X-CSRF-Token', session.csrfToken)
  const response = await fetch(url, {...init, credentials: 'same-origin', headers})
  const payload = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, detailMessage(payload, response.status), payload)
  return payload as T
}

export function privateKey(ownerRef: string | null, ...parts: unknown[]) {
  return ['owner', ownerRef, ...parts] as const
}

/** A private GET cached under the owner it belongs to. Changing owner changes the key, so nothing carries over. */
export function useApi<T>(url: string, refreshKey = 0) {
  const ownerRef = useOwner()
  const client = useQueryClient()
  const queryKey = privateKey(ownerRef, url, refreshKey)
  const query = useQuery({
    queryKey,
    queryFn: ({signal}) => requestJson<T>(url, {signal}),
    enabled: ownerRef !== null,
  })
  return {
    data: query.data ?? null,
    error: query.error,
    loading: query.isPending,
    setData: (next: T) => client.setQueryData(queryKey, next),
    refresh: () => client.invalidateQueries({queryKey}),
  }
}
