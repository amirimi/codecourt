import {createElement, type ReactNode} from 'react'
import {QueryClientProvider} from '@tanstack/react-query'
import {act, renderHook} from '@testing-library/react'
import {afterEach, describe, expect, it, vi} from 'vitest'
import {ApiError, IdentityChanged, adoptSession, onDrift, requestJson, useApi, type Drift} from './api'
import {OwnerContext} from './identity/owner'
import {createQueryClient} from './queryClient'

interface Held {
  url: string
  answer: (body: unknown, owner: string | null, status?: number) => Promise<void>
}

function heldNetwork() {
  const held: Held[] = []
  vi.stubGlobal('fetch', (url: string) =>
    new Promise<Response>((resolve) => {
      held.push({
        url,
        answer: async (body, owner, status = 200) => {
          const headers = new Headers()
          if (owner) headers.set('X-CodeCourt-Owner', owner)
          await act(async () => resolve(new Response(JSON.stringify(body), {status, headers})))
        },
      })
    }),
  )
  return held
}

afterEach(() => vi.unstubAllGlobals())

describe('responses are accepted only for the owner on screen', () => {
  it('drops a response served for another owner and reports the drift', async () => {
    const held = heldNetwork()
    const drifts: Drift[] = []
    const stop = onDrift((drift) => drifts.push(drift))
    adoptSession('alice', 'csrf-alice')
    const pending = requestJson('/api/history').catch((caught: unknown) => caught)
    await held[0].answer({secret: 'bob'}, 'bob')
    expect(await pending).toBeInstanceOf(IdentityChanged)
    expect(drifts).toEqual(['owner_changed'])
    stop()
  })

  it('drops a response that arrives after the owner on screen changed', async () => {
    const held = heldNetwork()
    adoptSession('alice', 'csrf-alice')
    const pending = requestJson('/api/history').catch((caught: unknown) => caught)
    adoptSession('bob', 'csrf-bob')
    await held[0].answer({secret: 'alice'}, 'alice')
    expect(await pending).toBeInstanceOf(IdentityChanged)
  })

  it('reports an ended session so the page asks who it is again', async () => {
    const held = heldNetwork()
    const drifts: Drift[] = []
    const stop = onDrift((drift) => drifts.push(drift))
    adoptSession('alice', 'csrf-alice')
    const pending = requestJson('/api/history').catch((caught: unknown) => caught)
    await held[0].answer({detail: {code: 'session_ended', message: 'Your session has ended.'}}, null, 401)
    expect(await pending).toBeInstanceOf(ApiError)
    expect(drifts).toEqual(['session_ended'])
    stop()
  })
})

describe('private queries are keyed by owner', () => {
  it('never shows one owner the data cached for another, even when the other answers late', async () => {
    const held = heldNetwork()
    const client = createQueryClient()
    const shown = {owner: 'alice'}
    function wrapper({children}: {children: ReactNode}) {
      return createElement(
        QueryClientProvider,
        {client},
        createElement(OwnerContext.Provider, {value: shown.owner}, children),
      )
    }
    adoptSession('alice', 'csrf-alice')
    const {result, rerender} = renderHook(() => useApi<{who: string}>('/api/home'), {wrapper})
    const alicesRequest = held[0]

    shown.owner = 'bob'
    adoptSession('bob', 'csrf-bob')
    rerender()
    expect(result.current.data).toBeNull()
    await alicesRequest.answer({who: 'alice'}, 'alice')
    expect(result.current.data).toBeNull()
    await held[1].answer({who: 'bob'}, 'bob')
    expect(result.current.data).toEqual({who: 'bob'})
    expect(client.getQueryData(['owner', 'alice', '/api/home', 0])).toBeUndefined()
  })
})
