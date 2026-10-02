import limits from '../../runtime/limits.json'
import manifest from '../../runtime/pyodide.json'

/**
 * Messages between the page, the sandboxed runner frame and its Worker. Each hop validates what it receives,
 * because the code under review runs in the Worker and can post anything. Sizes are bounded so a message can
 * never carry more than the server would accept.
 */

export const RUNTIME_FILES = ['pyodide.js', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json'] as const
export type RuntimeFileName = (typeof RUNTIME_FILES)[number]
export type RuntimeFiles = Record<RuntimeFileName, ArrayBuffer>

export const MAX_SCRIPT_CHARACTERS = 256 * 1024
export const MAX_DETAIL_CHARACTERS = 1024
export const MAX_OUTPUT_CHARACTERS = limits.output_bytes
export const MAX_WALL_CLOCK_MS = 60_000

export interface RuntimeRecord {
  name: 'pyodide'
  version: string
  implementation: string
  python: string
  platform: string
}

export const RUNTIME: RuntimeRecord = {
  name: 'pyodide',
  version: manifest.version,
  implementation: manifest.implementation,
  python: manifest.python,
  platform: manifest.platform,
}

export const RUNTIME_MANIFEST: Record<RuntimeFileName, {sha256: string; bytes: number}> = manifest.files

export type ExecutionResult =
  | {kind: 'exited'; exit_status: number; stdout: string; stderr: string}
  | {kind: 'timed_out'}
  | {kind: 'crashed'; detail: string}

export type ToFrame =
  | {type: 'runtime'; files: RuntimeFiles}
  | {type: 'run'; run_id: string; script: string; wall_clock_ms: number; output_bytes: number}
  | {type: 'stop'; run_id: string}

export type FromFrame =
  | {type: 'progress'; stage: 'starting' | 'ready'}
  | {type: 'failed'; detail: string}
  | {type: 'result'; run_id: string; duration_ms: number; result: ExecutionResult}

export type ToWorker = {type: 'load'; files: RuntimeFiles} | {type: 'run'; script: string; output_bytes: number}

export type FromWorker =
  | {type: 'loaded'}
  | {type: 'load_failed'; detail: string}
  | {type: 'exited'; exit_status: number; stdout: string; stderr: string}
  | {type: 'crashed'; detail: string}

type Fields = Record<string, unknown>

function fields(value: unknown): Fields | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null
  return value as Fields
}

function exactly(value: Fields, keys: string[]) {
  const present = Object.keys(value).sort()
  const expected = [...keys].sort()
  return present.length === expected.length && present.every((key, index) => key === expected[index])
}

function text(value: unknown, limit: number): value is string {
  return typeof value === 'string' && value.length <= limit
}

function wholeNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value)
}

function runId(value: unknown): value is string {
  return typeof value === 'string' && /^[0-9a-f-]{8,64}$/.test(value)
}

function files(value: unknown): value is RuntimeFiles {
  const candidate = fields(value)
  if (candidate === null || !exactly(candidate, [...RUNTIME_FILES])) return false
  return RUNTIME_FILES.every((name) => {
    const bytes = candidate[name]
    return bytes instanceof ArrayBuffer && bytes.byteLength === RUNTIME_MANIFEST[name].bytes
  })
}

export function parseResult(value: unknown): ExecutionResult | null {
  const candidate = fields(value)
  if (candidate === null) return null
  switch (candidate.kind) {
    case 'exited':
      if (!exactly(candidate, ['kind', 'exit_status', 'stdout', 'stderr'])) return null
      if (!wholeNumber(candidate.exit_status)) return null
      if (!text(candidate.stdout, MAX_OUTPUT_CHARACTERS) || !text(candidate.stderr, MAX_OUTPUT_CHARACTERS)) return null
      return {kind: 'exited', exit_status: candidate.exit_status, stdout: candidate.stdout, stderr: candidate.stderr}
    case 'timed_out':
      return exactly(candidate, ['kind']) ? {kind: 'timed_out'} : null
    case 'crashed':
      if (!exactly(candidate, ['kind', 'detail']) || !text(candidate.detail, MAX_DETAIL_CHARACTERS)) return null
      return {kind: 'crashed', detail: candidate.detail}
    default:
      return null
  }
}

export function parseFromFrame(value: unknown): FromFrame | null {
  const candidate = fields(value)
  if (candidate === null) return null
  switch (candidate.type) {
    case 'progress':
      if (!exactly(candidate, ['type', 'stage'])) return null
      if (candidate.stage !== 'starting' && candidate.stage !== 'ready') return null
      return {type: 'progress', stage: candidate.stage}
    case 'failed':
      if (!exactly(candidate, ['type', 'detail']) || !text(candidate.detail, MAX_DETAIL_CHARACTERS)) return null
      return {type: 'failed', detail: candidate.detail}
    case 'result': {
      if (!exactly(candidate, ['type', 'run_id', 'duration_ms', 'result'])) return null
      if (!runId(candidate.run_id) || !wholeNumber(candidate.duration_ms) || candidate.duration_ms < 0) return null
      const result = parseResult(candidate.result)
      if (result === null) return null
      return {type: 'result', run_id: candidate.run_id, duration_ms: candidate.duration_ms, result}
    }
    default:
      return null
  }
}

export function parseToFrame(value: unknown): ToFrame | null {
  const candidate = fields(value)
  if (candidate === null) return null
  switch (candidate.type) {
    case 'runtime':
      if (!exactly(candidate, ['type', 'files']) || !files(candidate.files)) return null
      return {type: 'runtime', files: candidate.files}
    case 'run':
      if (!exactly(candidate, ['type', 'run_id', 'script', 'wall_clock_ms', 'output_bytes'])) return null
      if (!runId(candidate.run_id) || !text(candidate.script, MAX_SCRIPT_CHARACTERS)) return null
      if (!wholeNumber(candidate.wall_clock_ms) || candidate.wall_clock_ms <= 0 || candidate.wall_clock_ms > MAX_WALL_CLOCK_MS) return null
      if (!wholeNumber(candidate.output_bytes) || candidate.output_bytes <= 0 || candidate.output_bytes > MAX_OUTPUT_CHARACTERS) return null
      return {
        type: 'run',
        run_id: candidate.run_id,
        script: candidate.script,
        wall_clock_ms: candidate.wall_clock_ms,
        output_bytes: candidate.output_bytes,
      }
    case 'stop':
      if (!exactly(candidate, ['type', 'run_id']) || !runId(candidate.run_id)) return null
      return {type: 'stop', run_id: candidate.run_id}
    default:
      return null
  }
}

export function parseFromWorker(value: unknown): FromWorker | null {
  const candidate = fields(value)
  if (candidate === null) return null
  switch (candidate.type) {
    case 'loaded':
      return exactly(candidate, ['type']) ? {type: 'loaded'} : null
    case 'load_failed':
      if (!exactly(candidate, ['type', 'detail']) || !text(candidate.detail, MAX_DETAIL_CHARACTERS)) return null
      return {type: 'load_failed', detail: candidate.detail}
    case 'exited':
      if (!exactly(candidate, ['type', 'exit_status', 'stdout', 'stderr']) || !wholeNumber(candidate.exit_status)) return null
      if (!text(candidate.stdout, MAX_OUTPUT_CHARACTERS) || !text(candidate.stderr, MAX_OUTPUT_CHARACTERS)) return null
      return {type: 'exited', exit_status: candidate.exit_status, stdout: candidate.stdout, stderr: candidate.stderr}
    case 'crashed':
      if (!exactly(candidate, ['type', 'detail']) || !text(candidate.detail, MAX_DETAIL_CHARACTERS)) return null
      return {type: 'crashed', detail: candidate.detail}
    default:
      return null
  }
}

export function isFrameReady(value: unknown) {
  const candidate = fields(value)
  return candidate !== null && exactly(candidate, ['type']) && candidate.type === 'ready'
}

export function isConnect(value: unknown) {
  const candidate = fields(value)
  return candidate !== null && exactly(candidate, ['type']) && candidate.type === 'connect'
}
