import {
  RUNTIME,
  RUNTIME_FILES,
  RUNTIME_MANIFEST,
  parseFromFrame,
  type ExecutionResult,
  type RuntimeFileName,
  type RuntimeFiles,
  type RuntimeRecord,
  type ToFrame,
} from './protocol'

export type RuntimeState =
  | {stage: 'idle'}
  | {stage: 'unsupported'}
  | {stage: 'downloading'; received: number; total: number}
  | {stage: 'verifying'}
  | {stage: 'starting'}
  | {stage: 'ready'}
  | {stage: 'running'}
  | {stage: 'failed'; detail: string}

export interface RunLimits {
  wall_clock_seconds: number
  output_bytes: number
}

export interface ExecutionReport {
  runtime: RuntimeRecord
  duration_ms: number
  result: ExecutionResult
}

export type RunOutcome = {status: 'finished'; report: ExecutionReport} | {status: 'stopped'}

export interface FrameConnection {
  send(message: ToFrame, transfer: Transferable[]): void
  onmessage: ((data: unknown) => void) | null
  close(): void
}

export interface ControllerDeps {
  supported(): boolean
  fetchFile(name: RuntimeFileName, received: (bytes: number) => void): Promise<ArrayBuffer>
  digest(bytes: ArrayBuffer): Promise<string>
  mountFrame(): Promise<FrameConnection>
  setTimer(callback: () => void, ms: number): number
  clearTimer(id: number): void
  randomId(): string
}

interface Pending {
  runId: string
  wallClockMs: number
  backstop: number
  resolve(outcome: RunOutcome): void
}

export const BACKSTOP_MARGIN_MS = 5_000
const TOTAL_BYTES = RUNTIME_FILES.reduce((sum, name) => sum + RUNTIME_MANIFEST[name].bytes, 0)

/**
 * The page's side of browser execution. It downloads the pinned runtime once per visit to the Investigate pages,
 * verifies every file against the manifest, hands the bytes to the sandboxed frame, and runs one script at a time.
 * A run that the frame never answers is ended by a backstop, and the whole frame is replaced.
 */
export class RuntimeController {
  private state: RuntimeState = {stage: 'idle'}
  private readonly listeners = new Set<() => void>()
  private connection: FrameConnection | null = null
  private pending: Pending | null = null
  private generation = 0

  constructor(private readonly deps: ControllerDeps) {}

  getState(): RuntimeState {
    return this.state
  }

  subscribe(listener: () => void) {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  start() {
    if (this.state.stage !== 'idle') return
    void this.prepare()
  }

  retry() {
    if (this.state.stage !== 'failed') return
    this.rebuild()
  }

  run(script: string, limits: RunLimits, signal?: AbortSignal): Promise<RunOutcome> {
    const connection = this.connection
    if (this.state.stage !== 'ready' || connection === null) return Promise.reject(new Error('Python is not ready yet.'))
    const runId = this.deps.randomId()
    const wallClockMs = Math.round(limits.wall_clock_seconds * 1000)
    return new Promise<RunOutcome>((resolve) => {
      const backstop = this.deps.setTimer(() => this.abandon(runId), wallClockMs + BACKSTOP_MARGIN_MS)
      this.pending = {runId, wallClockMs, backstop, resolve}
      this.set({stage: 'running'})
      connection.send({type: 'run', run_id: runId, script, wall_clock_ms: wallClockMs, output_bytes: limits.output_bytes}, [])
      if (signal?.aborted) this.stop()
      signal?.addEventListener('abort', () => this.stopRun(runId), {once: true})
    })
  }

  stop() {
    if (this.pending) this.stopRun(this.pending.runId)
  }

  dispose() {
    this.generation += 1
    this.settle({status: 'stopped'})
    this.connection?.close()
    this.connection = null
    this.set({stage: 'idle'})
  }

  private set(state: RuntimeState) {
    this.state = state
    for (const listener of this.listeners) listener()
  }

  private current(generation: number) {
    return generation === this.generation
  }

  private settle(outcome: RunOutcome) {
    const pending = this.pending
    if (pending === null) return
    this.pending = null
    this.deps.clearTimer(pending.backstop)
    pending.resolve(outcome)
  }

  private stopRun(runId: string) {
    if (this.pending?.runId !== runId) return
    this.connection?.send({type: 'stop', run_id: runId}, [])
    this.settle({status: 'stopped'})
    this.set({stage: 'starting'})
  }

  private abandon(runId: string) {
    const pending = this.pending
    if (pending?.runId !== runId) return
    this.settle({
      status: 'finished',
      report: {
        runtime: RUNTIME,
        duration_ms: pending.wallClockMs + BACKSTOP_MARGIN_MS,
        result: {kind: 'crashed', detail: 'The runner stopped answering.'},
      },
    })
    this.rebuild()
  }

  private rebuild() {
    this.generation += 1
    this.connection?.close()
    this.connection = null
    void this.prepare()
  }

  private async prepare() {
    if (!this.deps.supported()) {
      this.set({stage: 'unsupported'})
      return
    }
    const generation = this.generation
    try {
      const files = await this.download(generation)
      if (files === null || !this.current(generation)) return
      const connection = await this.deps.mountFrame()
      if (!this.current(generation)) {
        connection.close()
        return
      }
      this.connection = connection
      connection.onmessage = (data) => this.fromFrame(generation, data)
      this.set({stage: 'starting'})
      connection.send({type: 'runtime', files}, RUNTIME_FILES.map((name) => files[name]))
    } catch (failure) {
      if (this.current(generation)) this.set({stage: 'failed', detail: `Python could not be prepared. ${String(failure)}`})
    }
  }

  private async download(generation: number): Promise<RuntimeFiles | null> {
    let received = 0
    this.set({stage: 'downloading', received, total: TOTAL_BYTES})
    const buffers = await Promise.all(
      RUNTIME_FILES.map((name) =>
        this.deps.fetchFile(name, (bytes) => {
          received += bytes
          if (this.current(generation) && this.state.stage === 'downloading') {
            this.set({stage: 'downloading', received, total: TOTAL_BYTES})
          }
        }),
      ),
    )
    if (!this.current(generation)) return null
    this.set({stage: 'verifying'})
    const files = {} as RuntimeFiles
    for (const [index, name] of RUNTIME_FILES.entries()) {
      const digest = await this.deps.digest(buffers[index])
      if (digest !== RUNTIME_MANIFEST[name].sha256 || buffers[index].byteLength !== RUNTIME_MANIFEST[name].bytes) {
        this.set({stage: 'failed', detail: `${name} did not match its pinned digest. Reload the page to fetch it again.`})
        return null
      }
      files[name] = buffers[index]
    }
    return files
  }

  private fromFrame(generation: number, data: unknown) {
    if (!this.current(generation)) return
    const message = parseFromFrame(data)
    if (message === null) return
    switch (message.type) {
      case 'progress':
        if (this.pending === null) this.set({stage: message.stage})
        return
      case 'failed':
        this.settle({
          status: 'finished',
          report: {runtime: RUNTIME, duration_ms: 0, result: {kind: 'crashed', detail: message.detail}},
        })
        this.set({stage: 'failed', detail: message.detail})
        return
      case 'result':
        if (this.pending?.runId !== message.run_id) return
        this.settle({status: 'finished', report: {runtime: RUNTIME, duration_ms: message.duration_ms, result: message.result}})
        this.set({stage: 'starting'})
        return
    }
  }
}
