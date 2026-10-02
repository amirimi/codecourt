import {describe, expect, it} from 'vitest'
import limits from '../../runtime/limits.json'
import {
  MAX_OUTPUT_CHARACTERS,
  MAX_SCRIPT_CHARACTERS,
  RUNTIME,
  RUNTIME_FILES,
  RUNTIME_MANIFEST,
  isConnect,
  isFrameReady,
  parseFromFrame,
  parseFromWorker,
  parseToFrame,
} from './protocol'

const RUN_ID = '0f8fad5b-d9cb-469f-a165-70867728950e'

function runtimeFiles() {
  return Object.fromEntries(RUNTIME_FILES.map((name) => [name, new ArrayBuffer(RUNTIME_MANIFEST[name].bytes)]))
}

describe('the shared browser limits', () => {
  it('bound every message by the limits file the server reads too', () => {
    expect(MAX_OUTPUT_CHARACTERS).toBe(limits.output_bytes)
    expect(MAX_OUTPUT_CHARACTERS).toBe(16_384)
  })
})

describe('the runtime identity', () => {
  it('is the pinned Pyodide release from the manifest', () => {
    expect(RUNTIME).toEqual({name: 'pyodide', version: '314.0.7', implementation: 'CPython', python: '3.14.2', platform: 'emscripten'})
  })
})

describe('frame to parent', () => {
  it('accepts progress, failures and results in their exact shape', () => {
    expect(parseFromFrame({type: 'progress', stage: 'ready'})).toEqual({type: 'progress', stage: 'ready'})
    expect(parseFromFrame({type: 'failed', detail: 'no memory'})).toEqual({type: 'failed', detail: 'no memory'})
    const result = {type: 'result', run_id: RUN_ID, duration_ms: 40, result: {kind: 'exited', exit_status: 0, stdout: '{}', stderr: ''}}
    expect(parseFromFrame(result)).toEqual(result)
    expect(parseFromFrame({type: 'result', run_id: RUN_ID, duration_ms: 10_000, result: {kind: 'timed_out'}})).not.toBeNull()
  })

  it('refuses unknown types, extra fields, wrong types and oversized output', () => {
    const refused = [
      null,
      'ready',
      [],
      {type: 'progress', stage: 'done'},
      {type: 'progress', stage: 'ready', extra: 1},
      {type: 'failed', detail: 'x'.repeat(1025)},
      {type: 'result', run_id: 'not an id!', duration_ms: 1, result: {kind: 'timed_out'}},
      {type: 'result', run_id: RUN_ID, duration_ms: -1, result: {kind: 'timed_out'}},
      {type: 'result', run_id: RUN_ID, duration_ms: 1.5, result: {kind: 'timed_out'}},
      {type: 'result', run_id: RUN_ID, duration_ms: 1, result: {kind: 'exited', exit_status: '0', stdout: '', stderr: ''}},
      {type: 'result', run_id: RUN_ID, duration_ms: 1, result: {kind: 'exited', exit_status: 0, stdout: 'x'.repeat(MAX_OUTPUT_CHARACTERS + 1), stderr: ''}},
      {type: 'result', run_id: RUN_ID, duration_ms: 1, result: {kind: 'timed_out', stdout: ''}},
      {type: 'result', run_id: RUN_ID, duration_ms: 1, result: {kind: 'vanished'}},
    ]
    for (const message of refused) expect(parseFromFrame(message)).toBeNull()
  })
})

describe('parent to frame', () => {
  it('accepts the pinned files, a bounded run and a stop', () => {
    expect(parseToFrame({type: 'runtime', files: runtimeFiles()})).not.toBeNull()
    const run = {type: 'run', run_id: RUN_ID, script: 'print(1)', wall_clock_ms: 10_000, output_bytes: 16_384}
    expect(parseToFrame(run)).toEqual(run)
    expect(parseToFrame({type: 'stop', run_id: RUN_ID})).toEqual({type: 'stop', run_id: RUN_ID})
  })

  it('refuses a missing or resized file, an oversized script and unbounded limits', () => {
    const {['pyodide.js']: _dropped, ...missing} = runtimeFiles()
    const refused = [
      {type: 'runtime', files: missing},
      {type: 'runtime', files: {...runtimeFiles(), 'pyodide.js': new ArrayBuffer(3)}},
      {type: 'runtime', files: {...runtimeFiles(), 'extra.js': new ArrayBuffer(3)}},
      {type: 'run', run_id: RUN_ID, script: 'x'.repeat(MAX_SCRIPT_CHARACTERS + 1), wall_clock_ms: 10_000, output_bytes: 16_384},
      {type: 'run', run_id: RUN_ID, script: '', wall_clock_ms: 0, output_bytes: 16_384},
      {type: 'run', run_id: RUN_ID, script: '', wall_clock_ms: 600_000, output_bytes: 16_384},
      {type: 'run', run_id: RUN_ID, script: '', wall_clock_ms: 10_000, output_bytes: 16_385},
      {type: 'stop', run_id: RUN_ID, now: true},
    ]
    for (const message of refused) expect(parseToFrame(message)).toBeNull()
  })
})

describe('worker to frame', () => {
  it('accepts what the bootstrap posts and nothing else', () => {
    expect(parseFromWorker({type: 'loaded'})).toEqual({type: 'loaded'})
    expect(parseFromWorker({type: 'exited', exit_status: 1, stdout: '', stderr: 'Traceback'})).toEqual({
      type: 'exited',
      exit_status: 1,
      stdout: '',
      stderr: 'Traceback',
    })
    expect(parseFromWorker({type: 'exited', exit_status: 0, stdout: '', stderr: '', forged: true})).toBeNull()
    expect(parseFromWorker({type: 'result', run_id: RUN_ID})).toBeNull()
    expect(parseFromWorker({type: 'crashed', detail: 7})).toBeNull()
  })
})

describe('the handshake', () => {
  it('recognises only the exact ready and connect messages', () => {
    expect(isFrameReady({type: 'ready'})).toBe(true)
    expect(isFrameReady({type: 'ready', port: 1})).toBe(false)
    expect(isConnect({type: 'connect'})).toBe(true)
    expect(isConnect({type: 'ready'})).toBe(false)
  })
})
