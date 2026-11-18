import {Fragment, createContext, useContext, useEffect, useRef, useState, type ReactNode} from 'react'
import {useMutation, useQuery, useQueryClient, type Query, type QueryClient} from '@tanstack/react-query'
import {useLocation, useNavigate} from 'react-router-dom'
import {adoptSession, onDrift, requestIdentity} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {journeyEvent} from '../analytics'
import {recordVisit} from '../interactions'
import {forgetOwnerDrafts, moveOwnerDrafts} from '../investigation/draftStore'
import {IDENTITY_CHANGED, SESSION_ENDED, noticeForOutcome} from './notices'
import {OneTap, type OneTapResult} from './OneTap'
import {OwnerContext} from './owner'
import {isWelcome, welcomeEntry} from './welcome'
import type {Me, Notice, Provider, SignInOutcome} from './types'

export const ME_KEY = ['me'] as const
const CHANNEL = 'licode-identity'
const SIGN_IN_MARKER = 'signin'
const LOGIN_PATHS: Record<Provider, string> = {google: '/api/auth/login', github: '/api/auth/github/login'}

export type DraftChoice = 'keep' | 'delete'

export interface Identity {
  me: Me
  notice: Notice | null
  dismissNotice: () => void
  signIn: (keep: boolean, provider: Provider) => Promise<void>
  connectGitHub: (returnTo: string) => Promise<void>
  disconnectGitHub: () => Promise<void>
  signOut: (drafts: DraftChoice) => Promise<void>
  signOutEverywhere: (drafts: DraftChoice) => Promise<void>
  deleteActivity: (confirm: string) => Promise<void>
}

export const IdentityContext = createContext<Identity | null>(null)

export function useIdentity(): Identity {
  const identity = useContext(IdentityContext)
  if (identity === null) throw new Error('useIdentity is used outside IdentityProvider.')
  return identity
}

function openChannel(): BroadcastChannel | null {
  if (typeof BroadcastChannel === 'undefined') return null
  return new BroadcastChannel(CHANNEL)
}

/** Tell every other tab of this browser that the signed-in identity changed, so each asks the server again. */
function announce() {
  const channel = openChannel()
  if (!channel) return
  channel.postMessage('changed')
  channel.close()
}

function dropOtherOwners(client: QueryClient, ownerRef: string) {
  const predicate = (query: Query) => query.queryKey[0] === 'owner' && query.queryKey[1] !== ownerRef
  void client.cancelQueries({predicate})
  client.removeQueries({predicate})
}

function withoutMarker(search: string) {
  const params = new URLSearchParams(search)
  params.delete(SIGN_IN_MARKER)
  const rest = params.toString()
  if (!rest) return ''
  return `?${rest}`
}

/**
 * Who this browser is, from `/api/me`, and the only place that changes it. Everything below renders under a key
 * of the owner's reference, so a change of owner remounts every screen and hook, and private queries of any
 * other owner are cancelled and dropped. Returning from sign-in, the result is read and drafts follow merged work
 * before any screen mounts. An account that has not finished onboarding then goes to the wizard, which returns it
 * to the page it signed in from.
 */
export function IdentityProvider({children}: {children: ReactNode}) {
  const client = useQueryClient()
  const location = useLocation()
  const navigate = useNavigate()
  const [notice, setNotice] = useState<Notice | null>(null)
  const [settling, setSettling] = useState(() => new URLSearchParams(location.search).has(SIGN_IN_MARKER))
  const me = useQuery({
    queryKey: ME_KEY,
    queryFn: () => requestIdentity<Me>('/api/me'),
    staleTime: Infinity,
    refetchOnWindowFocus: true,
  })
  const current = me.data ?? null
  if (current) adoptSession(current.owner.ref, current.csrf_token)
  const ownerRef = current?.owner.ref ?? null
  const shownOwner = useRef<string | null>(null)

  useEffect(() => {
    if (ownerRef === null) return
    const previous = shownOwner.current
    shownOwner.current = ownerRef
    if (previous !== null && previous !== ownerRef) dropOtherOwners(client, ownerRef)
  }, [client, ownerRef])

  useEffect(() => {
    if (current?.notice === 'session_ended') setNotice(SESSION_ENDED)
  }, [current])

  useEffect(() => {
    if (ownerRef !== null && !settling) recordVisit()
  }, [ownerRef, settling])

  useEffect(() => {
    const refresh = () => void client.invalidateQueries({queryKey: ME_KEY})
    const stop = onDrift((drift) => {
      if (drift === 'owner_changed') setNotice(IDENTITY_CHANGED)
      refresh()
    })
    const channel = openChannel()
    channel?.addEventListener('message', refresh)
    return () => {
      stop()
      channel?.close()
    }
  }, [client])

  function welcomeIfNew(next: Me, returnTo: string) {
    if (next.account === null || next.account.onboarded) return
    navigate(welcomeEntry(next.account, next.github_available, returnTo), {replace: true})
  }

  useEffect(() => {
    if (!settling || ownerRef === null || current === null) return
    const landed = `${location.pathname}${withoutMarker(location.search)}`
    navigate(landed, {replace: true})
    requestIdentity<SignInOutcome>('/api/auth/outcome')
      .then((outcome) => {
        if (outcome.status === 'signed_in' && outcome.claim.mode === 'merged' && outcome.claim.guest_owner_ref) {
          moveOwnerDrafts(outcome.claim.guest_owner_ref, ownerRef)
        }
        if (!(outcome.status === 'connected' && isWelcome(landed))) setNotice(noticeForOutcome(outcome))
        if (outcome.status === 'signed_in') {
          journeyEvent({name: 'sign-in', method: 'redirect'})
          announce()
          welcomeIfNew(current, landed)
        }
        if (outcome.status === 'connected') announce()
      })
      .catch(() => setNotice(noticeForOutcome({status: 'failed'})))
      .finally(() => setSettling(false))
  }, [settling, ownerRef])

  const returnTo = `${location.pathname}${location.search}`
  const login = useMutation({
    mutationFn: ({keep, provider}: {keep: boolean; provider: Provider}) =>
      requestIdentity<{authorize_url: string}>(LOGIN_PATHS[provider], {
        method: 'POST',
        body: JSON.stringify({return_to: returnTo, keep_guest_work: keep}),
      }),
  })
  const connect = useMutation({
    mutationFn: (afterwards: string) =>
      requestIdentity<{authorize_url: string}>('/api/auth/github/connect', {
        method: 'POST',
        body: JSON.stringify({return_to: afterwards}),
      }),
  })
  const leave = useMutation({mutationFn: (path: string) => requestIdentity<Me>(path, {method: 'POST'})})
  const erase = useMutation({
    mutationFn: (confirm: string) =>
      requestIdentity<Me>('/api/account/delete', {method: 'POST', body: JSON.stringify({confirm})}),
  })

  if (me.isPending || settling) return <Loading label="Opening LiCode" />
  if (!current) return <Failure error={me.error ?? new Error('LiCode could not start a session.')} />
  const shown = current

  function settle(next: Me) {
    client.setQueryData(ME_KEY, next)
    announce()
  }

  function signedInWithOneTap({me: next, claim}: OneTapResult) {
    if (claim.mode === 'merged' && claim.guest_owner_ref) moveOwnerDrafts(claim.guest_owner_ref, next.owner.ref)
    setNotice(noticeForOutcome({status: 'signed_in', email: next.account?.email ?? null, claim}))
    journeyEvent({name: 'sign-in', method: 'one_tap'})
    settle(next)
    welcomeIfNew(next, returnTo)
  }

  async function leaveWith(path: string, drafts: DraftChoice) {
    if (drafts === 'delete') forgetOwnerDrafts(shown.owner.ref)
    settle(await leave.mutateAsync(path))
  }

  const identity: Identity = {
    me: shown,
    notice,
    dismissNotice: () => setNotice(null),
    signIn: async (keep, provider) => {
      const {authorize_url} = await login.mutateAsync({keep, provider})
      window.location.assign(authorize_url)
    },
    connectGitHub: async (afterwards) => {
      const {authorize_url} = await connect.mutateAsync(afterwards)
      window.location.assign(authorize_url)
    },
    disconnectGitHub: async () => {
      settle(await leave.mutateAsync('/api/account/github/disconnect'))
    },
    signOut: (drafts) => leaveWith('/api/auth/logout', drafts),
    signOutEverywhere: (drafts) => leaveWith('/api/auth/logout-everywhere', drafts),
    deleteActivity: async (confirm) => {
      const next = await erase.mutateAsync(confirm)
      forgetOwnerDrafts(shown.owner.ref)
      settle(next)
      navigate('/', {replace: true})
    },
  }

  return (
    <IdentityContext.Provider value={identity}>
      <OwnerContext.Provider value={shown.owner.ref}>
        <OneTap me={shown} onSignedIn={signedInWithOneTap} />
        <Fragment key={shown.owner.ref}>{children}</Fragment>
      </OwnerContext.Provider>
    </IdentityContext.Provider>
  )
}
