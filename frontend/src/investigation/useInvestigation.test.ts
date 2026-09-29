import {act, renderHook} from '@testing-library/react'
import {afterEach, describe, expect, it, vi} from 'vitest'
import {useInvestigation} from './useInvestigation'

interface Call {
  url: string
  body: unknown
  settle: (status: number, body: unknown) => Promise<void>
}

function controlledNetwork() {
  const calls: Call[] = []
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) =>
    new Promise<Response>((resolve) => {
      calls.push({
        url,
        body: init?.body ? JSON.parse(String(init.body)) : null,
        settle: async (status, body) => {
          await act(async () => resolve(new Response(JSON.stringify(body), {status})))
        },
      })
    }),
  )
  return {
    calls,
    next(fragment: string) {
      const index = calls.findIndex((call) => call.url.endsWith(fragment))
      if (index < 0) throw new Error(`No pending request for ${fragment}`)
      return calls.splice(index, 1)[0]
    },
  }
}

function workbench(id: string, runs: Array<{id: string; seq: number}> = [], lastSeq = runs.length) {
  return {
    case: {key: 'case'},
    investigation: {id, runs, last_seq: lastSeq, view: {seq: lastSeq, identity: {snapshot: `snapshot-${id}`}}},
  }
}

function ran(id: string, runId: string, seq: number) {
  return {...workbench(id, [{id: runId, seq}], seq), event: {id: runId, seq, kind: 'ran'}}
}

function mount(initial: string) {
  return renderHook(({id}: {id: string}) => useInvestigation('case', id), {initialProps: {id: initial}})
}

afterEach(() => vi.unstubAllGlobals())

describe('responses belong to the view that sent them', () => {
  it('sends the view the engineer was looking at with the command', async () => {
    const network = controlledNetwork()
    const {result} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A', [], 3))
    act(() => {
      void result.current.send({kind: 'decide', decision: 'merge', note: null})
    })
    const sent = network.next('/api/investigations/A/commands')
    expect(sent.body).toEqual({kind: 'decide', decision: 'merge', note: null, view: {seq: 3, identity: {snapshot: 'snapshot-A'}}})
  })

  it('drops a late success from A after B has loaded, and reports it as not applied', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    let outcome: unknown
    act(() => {
      void result.current.send({kind: 'run', check: 'check'}).then((value) => {
        outcome = value
      })
    })
    const late = network.next('/api/investigations/A/commands')
    rerender({id: 'B'})
    expect(result.current.data).toBeNull()
    expect(result.current.pending).toBeNull()
    await network.next('/api/investigations/B').settle(200, workbench('B', [{id: 'b-run', seq: 2}]))
    await late.settle(200, ran('A', 'a-run', 2))
    expect(result.current.data?.investigation.id).toBe('B')
    expect(result.current.freshRuns.size).toBe(0)
    expect(outcome).toMatchObject({ok: true, applied: false})
  })

  it('drops a late failure from A without touching B', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    let outcome: unknown
    act(() => {
      void result.current.send({kind: 'edit', source: 'x'}).then((value) => {
        outcome = value
      })
    })
    const late = network.next('/api/investigations/A/commands')
    rerender({id: 'B'})
    await network.next('/api/investigations/B').settle(200, workbench('B'))
    await late.settle(422, {detail: 'Line 1 does not parse'})
    expect(result.current.data?.investigation.id).toBe('B')
    expect(result.current.conflict).toBeNull()
    expect(outcome).toMatchObject({ok: false, applied: false})
  })

  it('refetches instead of applying when the engineer returns to A while its old request is pending', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    act(() => {
      void result.current.send({kind: 'run', check: 'check'})
    })
    const late = network.next('/api/investigations/A/commands')
    rerender({id: 'B'})
    await network.next('/api/investigations/B').settle(200, workbench('B'))
    rerender({id: 'A'})
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    await late.settle(200, ran('A', 'a-run', 1))
    expect(result.current.data?.investigation.runs).toEqual([])
    const refetch = network.next('/api/investigations/A')
    await refetch.settle(200, workbench('A', [{id: 'a-run', seq: 1}]))
    expect(result.current.data?.investigation.runs).toEqual([{id: 'a-run', seq: 1}])
    expect(result.current.freshRuns.has('a-run')).toBe(false)
  })

  it('keeps freshness to the run that was just executed, never to an equal sequence elsewhere', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    act(() => {
      void result.current.send({kind: 'run', check: 'check'})
    })
    await network.next('/api/investigations/A/commands').settle(200, ran('A', 'a-run', 2))
    expect(result.current.freshRuns.has('a-run')).toBe(true)
    rerender({id: 'B'})
    await network.next('/api/investigations/B').settle(200, workbench('B', [{id: 'b-run', seq: 2}]))
    expect(result.current.freshRuns.has('b-run')).toBe(false)
    expect(result.current.freshRuns.size).toBe(0)
  })

  it('holds a stale-view refusal as a conflict and shows the newer state only when asked', async () => {
    const network = controlledNetwork()
    const {result} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    let outcome: unknown
    act(() => {
      void result.current.send({kind: 'decide', decision: 'merge', note: 'mine'}).then((value) => {
        outcome = value
      })
    })
    const newer = workbench('A', [{id: 'other-tab', seq: 2}], 2)
    await network.next('/api/investigations/A/commands').settle(409, {
      detail: {
        message: 'This page was out of date, so nothing was recorded.',
        code: 'stale_view',
        reasons: ['The code under review changed since this page was loaded.'],
        workbench: newer,
      },
    })
    expect(outcome).toMatchObject({ok: false, applied: true, stale: true})
    expect(result.current.conflict?.reasons).toEqual(['The code under review changed since this page was loaded.'])
    expect(result.current.data?.investigation.runs).toEqual([])
    act(() => result.current.showCurrent())
    expect(result.current.data?.investigation.runs).toEqual([{id: 'other-tab', seq: 2}])
    expect(result.current.conflict).toBeNull()
    expect(network.calls).toEqual([])
  })

  it('ignores a completion that arrives after the workbench has closed', async () => {
    const network = controlledNetwork()
    const {result, unmount} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    let outcome: unknown
    act(() => {
      void result.current.send({kind: 'run', check: 'check'}).then((value) => {
        outcome = value
      })
    })
    const late = network.next('/api/investigations/A/commands')
    unmount()
    await late.settle(200, ran('A', 'a-run', 1))
    expect(outcome).toMatchObject({ok: true, applied: false})
  })
})
