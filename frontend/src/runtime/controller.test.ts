import {beforeEach, describe, expect, it} from 'vitest'
import {RuntimeController, type ControllerDeps, type FrameConnection, type RuntimeState} from './controller'
import {RUNTIME, RUNTIME_FILES, RUNTIME_MANIFEST, type RuntimeFileName, type ToFrame} from './protocol'

const LIMITS = {wall_clock_seconds: 10, output_bytes: 16_384}
const TOTAL = RUNTIME_FILES.reduce((sum, name) => sum + RUNTIME_MANIFEST[name].bytes, 0)

class FakeConnection implements FrameConnection {
  sent: Array<{message: ToFrame; transfer: Transferable[]}> = []
  closed = false
  onmessage: ((data: unknown) => void) | null = null

  send(message: ToFrame, transfer: Transferable[]) {
    this.sent.push({message, transfer})
  }

  close() {
    this.closed = true
  }

  deliver(data: unknown) {
    this.onmessage?.(data)
  }

  last() {
    return this.sent.at(-1)?.message
  }
}

let connections: FakeConnection[]
let fetched: RuntimeFileName[]
let digests: Partial<Record<RuntimeFileName, string>>
let timers: Map<number, () => void>
let ids: number
let supported: boolean
let states: RuntimeState[]

function deps(): ControllerDeps {
  return {
    supported: () => supported,
    fetchFile: async (name, received) => {
      fetched.push(name)
      received(RUNTIME_MANIFEST[name].bytes)
      const buffer = new ArrayBuffer(RUNTIME_MANIFEST[name].bytes)
      new Uint8Array(buffer)[0] = RUNTIME_FILES.indexOf(name)
      return buffer
    },
    digest: async (bytes) => {
      const name = RUNTIME_FILES[new Uint8Array(bytes)[0]]
      return digests[name] ?? RUNTIME_MANIFEST[name].sha256
    },
    mountFrame: async () => {
      const connection = new FakeConnection()
      connections.push(connection)
      return connection
    },
    setTimer: (callback) => {
      ids += 1
      timers.set(ids, callback)
      return ids
    },
    clearTimer: (id) => {
      timers.delete(id)
    },
    randomId: () => `0f8fad5b-d9cb-469f-a165-${String(ids).padStart(12, '0')}`,
  }
}

async function settle() {
  for (let index = 0; index < 20; index += 1) await Promise.resolve()
}

async function ready() {
  const controller = new RuntimeController(deps())
  controller.subscribe(() => states.push(controller.getState()))
  controller.start()
  await settle()
  connections[0].deliver({type: 'progress', stage: 'ready'})
  return controller
}

function runId(connection: FakeConnection) {
  const message = connection.last()
  if (message?.type !== 'run') throw new Error('No run was sent.')
  return message.run_id
}

beforeEach(() => {
  connections = []
  fetched = []
  digests = {}
  timers = new Map()
  ids = 0
  supported = true
  states = []
})

describe('preparing Python', () => {
  it('downloads with honest byte counts, verifies every digest, and hands the files to the frame', async () => {
    const controller = await ready()
    expect(fetched.sort()).toEqual([...RUNTIME_FILES].sort())
    const downloading = states.filter((state) => state.stage === 'downloading')
    expect(downloading.at(-1)).toEqual({stage: 'downloading', received: TOTAL, total: TOTAL})
    expect(states.map((state) => state.stage)).toContain('verifying')
    const runtime = connections[0].sent[0]
    expect(runtime.message.type).toBe('runtime')
    expect(runtime.transfer).toHaveLength(RUNTIME_FILES.length)
    expect(controller.getState()).toEqual({stage: 'ready'})
  })

  it('refuses a file whose digest differs and never builds the frame', async () => {
    digests['pyodide.asm.wasm'] = '0'.repeat(64)
    const controller = new RuntimeController(deps())
    controller.start()
    await settle()
    expect(controller.getState()).toEqual({
      stage: 'failed',
      detail: 'pyodide.asm.wasm did not match its pinned digest. Reload the page to fetch it again.',
    })
    expect(connections).toHaveLength(0)
  })

  it('stays failed when one download fails while the others are still reporting bytes', async () => {
    const late: Array<() => void> = []
    const failing: ControllerDeps = {
      ...deps(),
      fetchFile: async (name, received) => {
        if (name === 'pyodide.asm.wasm') throw new TypeError('Failed to fetch')
        await new Promise<void>((resolve) => {
          late.push(() => {
            received(RUNTIME_MANIFEST[name].bytes)
            resolve()
          })
        })
        return new ArrayBuffer(RUNTIME_MANIFEST[name].bytes)
      },
    }
    const controller = new RuntimeController(failing)
    controller.start()
    await settle()
    expect(controller.getState()).toEqual({stage: 'failed', detail: 'Python could not be prepared. TypeError: Failed to fetch'})
    for (const report of late) report()
    await settle()
    expect(controller.getState().stage).toBe('failed')
  })

  it('reports a browser without JavaScript Promise Integration as unsupported and downloads nothing', () => {
    supported = false
    const controller = new RuntimeController(deps())
    controller.start()
    expect(controller.getState()).toEqual({stage: 'unsupported'})
    expect(fetched).toEqual([])
  })

  it('shows a failed start and prepares again on retry', async () => {
    const controller = await ready()
    connections[0].deliver({type: 'failed', detail: 'no memory'})
    expect(controller.getState()).toEqual({stage: 'failed', detail: 'no memory'})
    controller.retry()
    await settle()
    expect(connections[0].closed).toBe(true)
    expect(connections).toHaveLength(2)
    expect(controller.getState()).toEqual({stage: 'starting'})
  })
})

describe('running a script', () => {
  it('sends the limits, returns the report with the pinned runtime, and waits for the next interpreter', async () => {
    const controller = await ready()
    const outcome = controller.run('print(1)', LIMITS)
    expect(controller.getState()).toEqual({stage: 'running'})
    const sent = connections[0].last()
    expect(sent).toMatchObject({type: 'run', script: 'print(1)', wall_clock_ms: 10_000, output_bytes: 16_384})
    const result = {kind: 'exited', exit_status: 0, stdout: '{}', stderr: ''}
    connections[0].deliver({type: 'result', run_id: 'aaaaaaaa-0000-4000-8000-000000000000', duration_ms: 1, result})
    connections[0].deliver({type: 'result', run_id: runId(connections[0]), duration_ms: 38, result})
    await expect(outcome).resolves.toEqual({status: 'finished', report: {runtime: RUNTIME, duration_ms: 38, result}})
    expect(controller.getState()).toEqual({stage: 'starting'})
    expect(timers.size).toBe(0)
  })

  it('stops on request, reports the stop, and ignores the result that arrives afterwards', async () => {
    const controller = await ready()
    const outcome = controller.run('print(1)', LIMITS)
    const id = runId(connections[0])
    controller.stop()
    expect(connections[0].last()).toEqual({type: 'stop', run_id: id})
    await expect(outcome).resolves.toEqual({status: 'stopped'})
    connections[0].deliver({type: 'result', run_id: id, duration_ms: 5, result: {kind: 'timed_out'}})
    expect(controller.getState()).toEqual({stage: 'starting'})
  })

  it('stops when the caller aborts, as it does when the owner or the page changes', async () => {
    const controller = await ready()
    const abort = new AbortController()
    const outcome = controller.run('print(1)', LIMITS, abort.signal)
    abort.abort()
    await expect(outcome).resolves.toEqual({status: 'stopped'})
    expect(connections[0].last()?.type).toBe('stop')
  })

  it('replaces the whole frame when no result arrives by the backstop', async () => {
    const controller = await ready()
    const outcome = controller.run('print(1)', LIMITS)
    const [backstop] = [...timers.values()]
    backstop()
    await expect(outcome).resolves.toEqual({
      status: 'finished',
      report: {runtime: RUNTIME, duration_ms: 15_000, result: {kind: 'crashed', detail: 'The runner stopped answering.'}},
    })
    await settle()
    expect(connections[0].closed).toBe(true)
    expect(connections).toHaveLength(2)
  })

  it('refuses to run before Python is ready', async () => {
    const controller = new RuntimeController(deps())
    await expect(controller.run('print(1)', LIMITS)).rejects.toThrow('Python is not ready yet.')
  })

  it('stops a pending run and closes the frame when disposed', async () => {
    const controller = await ready()
    const outcome = controller.run('print(1)', LIMITS)
    controller.dispose()
    await expect(outcome).resolves.toEqual({status: 'stopped'})
    expect(connections[0].closed).toBe(true)
    connections[0].deliver({type: 'progress', stage: 'ready'})
    expect(controller.getState()).toEqual({stage: 'idle'})
  })
})
