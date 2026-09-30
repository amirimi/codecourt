import {createElement, type ReactNode} from 'react'
import {QueryClientProvider} from '@tanstack/react-query'
import {act, renderHook} from '@testing-library/react'
import {afterEach, describe, expect, it, vi} from 'vitest'
import {adoptSession} from '../api'
import {OwnerContext} from '../identity/owner'
import {createQueryClient} from '../queryClient'
import {useInvestigation, type Execute} from './useInvestigation'
import type {RunOutcome} from '../runtime/controller'
import {RUNTIME} from '../runtime/protocol'

interface Call {
  url: string
  headers: Headers
  body: unknown
  settle: (status: number, body: unknown, owner?: string) => Promise<void>
}

function controlledNetwork() {
  const calls: Call[] = []
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) =>
    new Promise<Response>((resolve) => {
      calls.push({
        url,
        headers: new Headers(init?.headers),
        body: init?.body ? JSON.parse(String(init.body)) : null,
        settle: async (status, body, owner) => {
          const headers = new Headers()
          if (owner) headers.set('X-LiCode-Owner', owner)
          await act(async () => resolve(new Response(JSON.stringify(body), {status, headers})))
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

function skipped(id: string, runs: Array<{id: string; seq: number}>, seq: number) {
  return {...workbench(id, runs, seq), event: {id: `skip-${seq}`, seq, kind: 'skipped_prediction'}}
}

const PREPARED = {
  check: 'check',
  script: 'print(1)',
  script_sha256: 'a'.repeat(64),
  runtime: RUNTIME,
  limits: {wall_clock_seconds: 10, output_bytes: 65_536},
}
const REPORT = {runtime: RUNTIME, duration_ms: 38, result: {kind: 'exited', exit_status: 0, stdout: '{}', stderr: ''}} as const

function fakeRuntime() {
  const calls: Array<{script: string; limits: unknown; signal: AbortSignal}> = []
  let settle: ((outcome: RunOutcome) => void) | null = null
  const execute: Execute = (script, limits, signal) => {
    calls.push({script, limits, signal})
    return new Promise((resolve) => {
      settle = resolve
      signal.addEventListener('abort', () => resolve({status: 'stopped'}))
    })
  }
  return {
    calls,
    execute,
    async finish(outcome: RunOutcome = {status: 'finished', report: REPORT}) {
      await act(async () => settle?.(outcome))
    },
  }
}

interface Shown {
  owner: string
}

function mount(initial: string | null, shown: Shown = {owner: 'owner-a'}) {
  const client = createQueryClient()
  function wrapper({children}: {children: ReactNode}) {
    return createElement(
      QueryClientProvider,
      {client},
      createElement(OwnerContext.Provider, {value: shown.owner}, children),
    )
  }
  return renderHook(({id}: {id: string | null}) => useInvestigation('case', id), {initialProps: {id: initial}, wrapper})
}

afterEach(() => vi.unstubAllGlobals())

describe('responses belong to the view that sent them', () => {
  it('sends the view the engineer was looking at with the command', async () => {
    const network = controlledNetwork()
    const {result} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A', [], 3))
    await act(async () => {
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
    await act(async () => {
      void result.current.send({kind: 'edit', source: 'x'}).then((value) => {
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
    await act(async () => {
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
    await act(async () => {
      void result.current.send({kind: 'edit', source: 'x'})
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
    const browser = fakeRuntime()
    await act(async () => {
      void result.current.runCheck('check', browser.execute)
    })
    await network.next('/api/investigations/A/runs/prepare').settle(200, PREPARED)
    await browser.finish()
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
    await act(async () => {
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
    await act(async () => {
      void result.current.send({kind: 'edit', source: 'x'}).then((value) => {
        outcome = value
      })
    })
    const late = network.next('/api/investigations/A/commands')
    unmount()
    await late.settle(200, ran('A', 'a-run', 1))
    expect(outcome).toMatchObject({ok: true, applied: false})
  })
})

describe('a run in the browser', () => {
  it('prepares from the view shown, runs the returned script, and records it as one pending action', async () => {
    const network = controlledNetwork()
    const {result} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A', [], 3))
    const browser = fakeRuntime()
    let outcome: unknown
    await act(async () => {
      void result.current.runCheck('check', browser.execute).then((value) => {
        outcome = value
      })
    })
    const prepare = network.next('/api/investigations/A/runs/prepare')
    expect(prepare.body).toEqual({check: 'check', view: {seq: 3, identity: {snapshot: 'snapshot-A'}}})
    expect(result.current.pending).toEqual({kind: 'run', check: 'check'})
    await prepare.settle(200, PREPARED)
    expect(browser.calls[0]).toMatchObject({script: 'print(1)', limits: {wall_clock_seconds: 10, output_bytes: 65_536}})
    const busy = await result.current.send({kind: 'skip_prediction'})
    expect(busy).toMatchObject({ok: false, message: 'Another action is still in progress.'})
    await browser.finish()
    const record = network.next('/api/investigations/A/commands')
    expect(record.body).toEqual({
      kind: 'run',
      check: 'check',
      execution: {script_sha256: 'a'.repeat(64), ...REPORT},
      view: {seq: 3, identity: {snapshot: 'snapshot-A'}},
    })
    await record.settle(200, ran('A', 'a-run', 4))
    expect(outcome).toMatchObject({ok: true, applied: true})
    expect(result.current.pending).toBeNull()
  })

  it('refuses a stale view before anything runs and holds the conflict', async () => {
    const network = controlledNetwork()
    const {result} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    const browser = fakeRuntime()
    let outcome: unknown
    await act(async () => {
      void result.current.runCheck('check', browser.execute).then((value) => {
        outcome = value
      })
    })
    await network.next('/api/investigations/A/runs/prepare').settle(409, {
      detail: {message: 'out of date', code: 'stale_view', reasons: ['The code under review changed.'], workbench: workbench('A', [], 2)},
    })
    expect(browser.calls).toEqual([])
    expect(outcome).toMatchObject({ok: false, applied: true, stale: true})
    expect(result.current.conflict?.reasons).toEqual(['The code under review changed.'])
  })

  it('records nothing when the engineer stops the run', async () => {
    const network = controlledNetwork()
    const {result} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    const browser = fakeRuntime()
    let outcome: unknown
    await act(async () => {
      void result.current.runCheck('check', browser.execute).then((value) => {
        outcome = value
      })
    })
    await network.next('/api/investigations/A/runs/prepare').settle(200, PREPARED)
    await act(async () => result.current.stopRun())
    expect(browser.calls[0].signal.aborted).toBe(true)
    expect(outcome).toMatchObject({ok: false, applied: true, message: 'Stopped. Nothing was recorded.'})
    expect(network.calls).toEqual([])
    expect(result.current.pending).toBeNull()
  })

  it('stops a run in flight when the owner changes and never records it for either owner', async () => {
    const network = controlledNetwork()
    const shown = {owner: 'owner-a'}
    adoptSession('owner-a', 'csrf-a')
    const {result, rerender} = mount('A', shown)
    await network.next('/api/investigations/A').settle(200, workbench('A'), 'owner-a')
    const browser = fakeRuntime()
    let outcome: unknown
    await act(async () => {
      void result.current.runCheck('check', browser.execute).then((value) => {
        outcome = value
      })
    })
    await network.next('/api/investigations/A/runs/prepare').settle(200, PREPARED, 'owner-a')
    shown.owner = 'owner-b'
    adoptSession('owner-b', 'csrf-b')
    await act(async () => rerender({id: 'A'}))
    expect(browser.calls[0].signal.aborted).toBe(true)
    await browser.finish()
    expect(outcome).toMatchObject({ok: false, applied: false})
    expect(network.calls.map((call) => call.url)).toEqual(['/api/investigations/A'])
  })
})

describe('a load never replaces newer state or reports for another investigation', () => {
  it('keeps a command that landed while the load started by address normalization was held', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount(null)
    await network.next('/api/cases/case/investigation').settle(200, workbench('A', [], 0))
    rerender({id: 'A'})
    const held = network.next('/api/investigations/A')
    let outcome: unknown
    await act(async () => {
      void result.current.send({kind: 'skip_prediction'}).then((value) => {
        outcome = value
      })
    })
    await network.next('/api/investigations/A/commands').settle(200, skipped('A', [], 1))
    expect(outcome).toMatchObject({ok: true, applied: true})
    await held.settle(200, workbench('A', [], 0))
    expect(result.current.data?.investigation.last_seq).toBe(1)
    expect(result.current.loading).toBe(false)
    expect(result.current.error).toBeNull()
  })

  it('still shows a held load that carries newer events than the command it follows', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount(null)
    await network.next('/api/cases/case/investigation').settle(200, workbench('A', [], 0))
    rerender({id: 'A'})
    const held = network.next('/api/investigations/A')
    await act(async () => {
      void result.current.send({kind: 'skip_prediction'})
    })
    await network.next('/api/investigations/A/commands').settle(200, skipped('A', [], 1))
    await held.settle(200, workbench('A', [{id: 'other-tab', seq: 2}], 2))
    expect(result.current.data?.investigation.last_seq).toBe(2)
  })

  it('does not replace a command result with the error of a load issued before it', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount(null)
    await network.next('/api/cases/case/investigation').settle(200, workbench('A', [], 0))
    rerender({id: 'A'})
    const held = network.next('/api/investigations/A')
    await act(async () => {
      void result.current.send({kind: 'skip_prediction'})
    })
    await network.next('/api/investigations/A/commands').settle(200, skipped('A', [], 1))
    await held.settle(500, {detail: 'The investigation could not be read.'})
    expect(result.current.error).toBeNull()
    expect(result.current.loading).toBe(false)
    expect(result.current.data?.investigation.last_seq).toBe(1)
  })

  it('keeps B on screen when the load for A that was left behind completes afterwards', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    const left = network.next('/api/investigations/A')
    rerender({id: 'B'})
    await network.next('/api/investigations/B').settle(200, workbench('B'))
    await left.settle(200, workbench('A'))
    expect(result.current.data?.investigation.id).toBe('B')
    expect(result.current.loading).toBe(false)
  })

  it('never shows the error or completion of a load for A while B is loading', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    const left = network.next('/api/investigations/A')
    rerender({id: 'B'})
    const loading = network.next('/api/investigations/B')
    await left.settle(500, {detail: 'A is unavailable.'})
    expect(result.current.error).toBeNull()
    expect(result.current.loading).toBe(true)
    expect(result.current.data).toBeNull()
    await loading.settle(200, workbench('B'))
    expect(result.current.data?.investigation.id).toBe('B')
    expect(result.current.error).toBeNull()
  })

  it('reloads A when its old command lands while A is loading again, and ignores the load that missed it', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    await act(async () => {
      void result.current.send({kind: 'edit', source: 'x'})
    })
    const late = network.next('/api/investigations/A/commands')
    rerender({id: 'B'})
    await network.next('/api/investigations/B').settle(200, workbench('B'))
    rerender({id: 'A'})
    const missed = network.next('/api/investigations/A')
    await late.settle(200, ran('A', 'a-run', 1))
    const reload = network.next('/api/investigations/A')
    await reload.settle(200, workbench('A', [{id: 'a-run', seq: 1}]))
    await missed.settle(200, workbench('A'))
    expect(result.current.data?.investigation.runs).toEqual([{id: 'a-run', seq: 1}])
    expect(result.current.freshRuns.size).toBe(0)
  })

  it('keeps a command made while the reload for an old result was pending', async () => {
    const network = controlledNetwork()
    const {result, rerender} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    await act(async () => {
      void result.current.send({kind: 'edit', source: 'x'})
    })
    const late = network.next('/api/investigations/A/commands')
    rerender({id: 'B'})
    await network.next('/api/investigations/B').settle(200, workbench('B'))
    rerender({id: 'A'})
    await network.next('/api/investigations/A').settle(200, workbench('A'))
    await late.settle(200, ran('A', 'a-run', 1))
    const reload = network.next('/api/investigations/A')
    await act(async () => {
      void result.current.send({kind: 'skip_prediction'})
    })
    await network.next('/api/investigations/A/commands').settle(200, skipped('A', [{id: 'a-run', seq: 1}], 2))
    await reload.settle(200, workbench('A', [{id: 'a-run', seq: 1}], 1))
    expect(result.current.data?.investigation.last_seq).toBe(2)
    expect(result.current.loading).toBe(false)
  })
})

describe('an owner change ends every visit of the previous owner', () => {
  it('drops a late command result and a late load from the previous owner', async () => {
    const network = controlledNetwork()
    const shown = {owner: 'owner-a'}
    adoptSession('owner-a', 'csrf-a')
    const {result, rerender} = mount('A', shown)
    await network.next('/api/investigations/A').settle(200, workbench('A'), 'owner-a')
    let outcome: unknown
    await act(async () => {
      void result.current.send({kind: 'edit', source: 'x'}).then((value) => {
        outcome = value
      })
    })
    const late = network.next('/api/investigations/A/commands')

    shown.owner = 'owner-b'
    adoptSession('owner-b', 'csrf-b')
    rerender({id: 'A'})
    expect(result.current.data).toBeNull()
    expect(result.current.pending).toBeNull()
    const reload = network.next('/api/investigations/A')

    await late.settle(200, {...workbench('A', [], 1), event: {id: 'e', seq: 1, kind: 'edited'}}, 'owner-a')
    expect(outcome).toMatchObject({ok: false, applied: false})
    expect(result.current.data).toBeNull()
    await reload.settle(404, {detail: 'Investigation not found'}, 'owner-b')
    expect(result.current.data).toBeNull()
    expect(result.current.error?.message).toBe('Investigation not found')
  })

  it('refuses a response served for another owner than the one on screen', async () => {
    const network = controlledNetwork()
    adoptSession('owner-a', 'csrf-a')
    const {result} = mount('A')
    await network.next('/api/investigations/A').settle(200, workbench('A'), 'owner-b')
    expect(result.current.data).toBeNull()
    expect(result.current.error?.name).toBe('IdentityChanged')
  })

  it('sends the CSRF token of the session on screen with commands and never with reads', async () => {
    const network = controlledNetwork()
    adoptSession('owner-a', 'csrf-a')
    const {result} = mount('A')
    const read = network.next('/api/investigations/A')
    expect(read.headers.get('X-CSRF-Token')).toBeNull()
    await read.settle(200, workbench('A'), 'owner-a')
    await act(async () => {
      void result.current.send({kind: 'skip_prediction'})
    })
    expect(network.next('/api/investigations/A/commands').headers.get('X-CSRF-Token')).toBe('csrf-a')
  })
})
