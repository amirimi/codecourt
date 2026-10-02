import {beforeEach, describe, expect, it} from 'vitest'
import {createFrameHost, type PortLike, type WorkerLike} from './frameHost'
import {RUNTIME_FILES, RUNTIME_MANIFEST, type FromFrame, type ToWorker} from './protocol'

const RUN_ID = '0f8fad5b-d9cb-469f-a165-70867728950e'

class FakeWorker implements WorkerLike {
  received: ToWorker[] = []
  terminated = false
  onmessage: ((event: {data: unknown}) => void) | null = null
  onerror: ((event: {message?: string}) => void) | null = null

  postMessage(message: ToWorker) {
    this.received.push(message)
  }

  terminate() {
    this.terminated = true
  }

  post(data: unknown) {
    this.onmessage?.({data})
  }
}

class FakePort implements PortLike {
  sent: FromFrame[] = []
  onmessage: ((event: {data: unknown}) => void) | null = null

  postMessage(message: FromFrame) {
    this.sent.push(message)
  }

  deliver(data: unknown) {
    this.onmessage?.({data})
  }
}

function files() {
  return Object.fromEntries(RUNTIME_FILES.map((name) => [name, new ArrayBuffer(RUNTIME_MANIFEST[name].bytes)]))
}

let workers: FakeWorker[]
let port: FakePort
let clock: number
let timers: Map<number, {at: number; callback: () => void}>

function advance(ms: number) {
  clock += ms
  for (const [id, timer] of [...timers]) {
    if (timer.at <= clock) {
      timers.delete(id)
      timer.callback()
    }
  }
}

function start() {
  const host = createFrameHost({
    createWorker: () => {
      const worker = new FakeWorker()
      workers.push(worker)
      return worker
    },
    now: () => clock,
    setTimer: (callback, ms) => {
      const id = timers.size + 1 + Math.floor(clock)
      timers.set(id, {at: clock + ms, callback})
      return id
    },
    clearTimer: (id) => {
      timers.delete(id)
    },
  })
  host.connect(port)
  return host
}

function ready() {
  start()
  port.deliver({type: 'runtime', files: files()})
  workers[0].post({type: 'loaded'})
}

function run(script = 'print(1)') {
  port.deliver({type: 'run', run_id: RUN_ID, script, wall_clock_ms: 10_000, output_bytes: 16_384})
}

beforeEach(() => {
  workers = []
  port = new FakePort()
  clock = 0
  timers = new Map()
})

describe('preparing an interpreter', () => {
  it('starts a Worker with the files and reports when Python is ready', () => {
    start()
    port.deliver({type: 'runtime', files: files()})
    expect(workers).toHaveLength(1)
    expect(workers[0].received[0].type).toBe('load')
    expect(port.sent).toEqual([{type: 'progress', stage: 'starting'}])
    workers[0].post({type: 'loaded'})
    expect(port.sent.at(-1)).toEqual({type: 'progress', stage: 'ready'})
  })

  it('reports a failed start and ignores anything the parent sends that is not in the protocol', () => {
    start()
    port.deliver({type: 'runtime', files: {}})
    port.deliver({type: 'evaluate', code: 'alert(1)'})
    expect(workers).toHaveLength(0)
    port.deliver({type: 'runtime', files: files()})
    workers[0].post({type: 'load_failed', detail: 'no memory'})
    expect(port.sent.at(-1)).toEqual({type: 'failed', detail: 'no memory'})
    expect(workers[0].terminated).toBe(true)
  })
})

describe('running one script', () => {
  it('returns what the Worker reported, then replaces the Worker with a fresh interpreter', () => {
    ready()
    run()
    expect(workers[0].received.at(-1)).toEqual({type: 'run', script: 'print(1)', output_bytes: 16_384})
    advance(40)
    workers[0].post({type: 'exited', exit_status: 0, stdout: '{}', stderr: ''})
    expect(port.sent.at(-2)).toEqual({
      type: 'result',
      run_id: RUN_ID,
      duration_ms: 40,
      result: {kind: 'exited', exit_status: 0, stdout: '{}', stderr: ''},
    })
    expect(workers[0].terminated).toBe(true)
    expect(workers).toHaveLength(2)
    expect(port.sent.at(-1)).toEqual({type: 'progress', stage: 'starting'})
  })

  it('stops the Worker at the wall clock and ignores what it posts afterwards', () => {
    ready()
    run()
    advance(10_000)
    expect(port.sent.at(-2)).toEqual({type: 'result', run_id: RUN_ID, duration_ms: 10_000, result: {kind: 'timed_out'}})
    expect(workers[0].terminated).toBe(true)
    const sent = port.sent.length
    workers[0].post({type: 'exited', exit_status: 0, stdout: '{}', stderr: ''})
    expect(port.sent).toHaveLength(sent)
    expect(workers).toHaveLength(2)
  })

  it('stops on request without reporting a result', () => {
    ready()
    run()
    port.deliver({type: 'stop', run_id: RUN_ID})
    expect(workers[0].terminated).toBe(true)
    expect(port.sent.some((message) => message.type === 'result')).toBe(false)
    expect(timers.size).toBe(0)
    expect(workers).toHaveLength(2)
  })

  it('reports a malformed Worker message or a Worker error as a crash', () => {
    ready()
    run()
    workers[0].post({type: 'exited', exit_status: 0, stdout: '{}', stderr: '', forged: true})
    expect(port.sent.at(-2)).toMatchObject({type: 'result', result: {kind: 'crashed', detail: 'The runner sent a malformed message.'}})
    workers[1].post({type: 'loaded'})
    port.deliver({type: 'run', run_id: 'aaaaaaaa-0000-4000-8000-000000000000', script: '', wall_clock_ms: 10_000, output_bytes: 16_384})
    workers[1].onerror?.({message: 'out of memory'})
    expect(port.sent.at(-2)).toMatchObject({type: 'result', result: {kind: 'crashed', detail: 'out of memory'}})
  })

  it('refuses a run while no interpreter is ready', () => {
    start()
    port.deliver({type: 'runtime', files: files()})
    run()
    expect(port.sent.at(-1)).toEqual({
      type: 'result',
      run_id: RUN_ID,
      duration_ms: 0,
      result: {kind: 'crashed', detail: 'Python was not ready yet.'},
    })
  })
})
