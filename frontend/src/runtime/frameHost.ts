import {
  MAX_DETAIL_CHARACTERS,
  parseFromWorker,
  parseToFrame,
  type ExecutionResult,
  type FromFrame,
  type RuntimeFiles,
  type ToWorker,
} from './protocol'

export interface WorkerLike {
  postMessage(message: ToWorker): void
  terminate(): void
  onmessage: ((event: {data: unknown}) => void) | null
  onerror: ((event: {message?: string}) => void) | null
}

export interface PortLike {
  postMessage(message: FromFrame): void
  onmessage: ((event: {data: unknown}) => void) | null
}

export interface FrameDeps {
  createWorker(): WorkerLike
  now(): number
  setTimer(callback: () => void, ms: number): number
  clearTimer(id: number): void
}

interface Running {
  runId: string
  startedAt: number
  timer: number
}

interface Interpreter {
  worker: WorkerLike
  ready: boolean
  running: Running | null
}

const MALFORMED = 'The runner sent a malformed message.'

function bounded(detail: string) {
  return detail.slice(0, MAX_DETAIL_CHARACTERS)
}

/**
 * The runner frame. It keeps the runtime files, prepares one Worker with a fresh interpreter at a time, runs one
 * script in it under the wall clock, reports what the Worker said, and then replaces that Worker. Nothing a
 * Worker posts after it was replaced reaches the page.
 */
export function createFrameHost(deps: FrameDeps) {
  let port: PortLike | null = null
  let files: RuntimeFiles | null = null
  let interpreter: Interpreter | null = null

  function send(message: FromFrame) {
    port?.postMessage(message)
  }

  function discard() {
    if (interpreter === null) return
    if (interpreter.running) deps.clearTimer(interpreter.running.timer)
    interpreter.worker.onmessage = null
    interpreter.worker.onerror = null
    interpreter.worker.terminate()
    interpreter = null
  }

  function prepare() {
    discard()
    if (files === null) return
    const worker = deps.createWorker()
    const current: Interpreter = {worker, ready: false, running: null}
    interpreter = current
    worker.onmessage = (event) => fromWorker(current, event.data)
    worker.onerror = (event) => failed(current, bounded(event.message || 'The Python Worker stopped.'))
    worker.postMessage({type: 'load', files})
    send({type: 'progress', stage: 'starting'})
  }

  function finish(current: Interpreter, result: ExecutionResult) {
    const running = current.running
    if (running === null) return
    send({type: 'result', run_id: running.runId, duration_ms: Math.round(deps.now() - running.startedAt), result})
    prepare()
  }

  function failed(current: Interpreter, detail: string) {
    if (current !== interpreter) return
    if (current.running) {
      finish(current, {kind: 'crashed', detail})
      return
    }
    discard()
    send({type: 'failed', detail})
  }

  function fromWorker(current: Interpreter, data: unknown) {
    if (current !== interpreter) return
    const message = parseFromWorker(data)
    if (message === null) {
      failed(current, MALFORMED)
      return
    }
    switch (message.type) {
      case 'loaded':
        if (current.ready || current.running) {
          failed(current, MALFORMED)
          return
        }
        current.ready = true
        send({type: 'progress', stage: 'ready'})
        return
      case 'load_failed':
        failed(current, message.detail)
        return
      case 'exited':
        if (!current.running) {
          failed(current, MALFORMED)
          return
        }
        finish(current, {kind: 'exited', exit_status: message.exit_status, stdout: message.stdout, stderr: message.stderr})
        return
      case 'crashed':
        failed(current, message.detail)
        return
    }
  }

  function run(runId: string, script: string, wallClockMs: number, outputBytes: number) {
    const current = interpreter
    if (current === null || !current.ready || current.running) {
      send({type: 'result', run_id: runId, duration_ms: 0, result: {kind: 'crashed', detail: 'Python was not ready yet.'}})
      return
    }
    const timer = deps.setTimer(() => finish(current, {kind: 'timed_out'}), wallClockMs)
    current.running = {runId, startedAt: deps.now(), timer}
    current.worker.postMessage({type: 'run', script, output_bytes: outputBytes})
  }

  function stop(runId: string) {
    if (interpreter?.running?.runId !== runId) return
    prepare()
  }

  function fromParent(data: unknown) {
    const message = parseToFrame(data)
    if (message === null) return
    switch (message.type) {
      case 'runtime':
        if (files !== null) return
        files = message.files
        prepare()
        return
      case 'run':
        run(message.run_id, message.script, message.wall_clock_ms, message.output_bytes)
        return
      case 'stop':
        stop(message.run_id)
        return
    }
  }

  return {
    connect(connected: PortLike) {
      if (port !== null) return
      port = connected
      port.onmessage = (event) => fromParent(event.data)
    },
  }
}
