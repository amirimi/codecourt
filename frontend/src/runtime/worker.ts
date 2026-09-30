import {MAX_DETAIL_CHARACTERS, type FromWorker, type RuntimeFileName, type RuntimeFiles} from './protocol'

/**
 * Runs inside the classic Worker the runner frame creates from a blob. The Worker receives the verified runtime
 * files, loads Pyodide from blob URLs because the sandbox has no network, and runs one composed check script the
 * way `python3 check.py` would. Pyodide's own `asyncio.run` shares one event loop across calls and never cancels
 * leftover tasks, so the bootstrap restores CPython's, which the fidelity suite compares against native CPython.
 */

export const BOOTSTRAP = `
import asyncio
import asyncio.runners
import runpy
import sys
import traceback
from asyncio import events

from pyodide.webloop import WebLoop


def idle_web_loop():
    loop = WebLoop()
    events._set_running_loop(None)
    return loop


def run_like_cpython(main, debug=None, loop_factory=None):
    events._set_running_loop(None)
    try:
        return asyncio.runners.run(main, debug=debug, loop_factory=loop_factory or idle_web_loop)
    finally:
        events._set_running_loop(None)


asyncio.run = run_like_cpython


def exit_status(code):
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1


def run_check():
    sys.argv = ["check.py"]
    try:
        runpy.run_path("check.py", run_name="__main__")
    except SystemExit as stop:
        return exit_status(stop.code)
    except BaseException:
        traceback.print_exc()
        return 1
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
    return 0
`

interface PyCallable {
  callPromising(): Promise<unknown>
  destroy(): void
}

interface Pyodide {
  runPython(code: string): unknown
  globals: {get(name: string): PyCallable}
  FS: {writeFile(path: string, data: string): void}
  setStdout(options: {write(buffer: Uint8Array): number}): void
  setStderr(options: {write(buffer: Uint8Array): number}): void
}

interface LoadOptions {
  indexURL: string
  stdLibURL: string
  lockFileContents: string
  createPyodideModule: unknown
  stdout(text: string): void
  stderr(text: string): void
}

export interface WorkerScope {
  onmessage: ((event: {data: unknown}) => void) | null
  postMessage(message: FromWorker): void
  importScripts(...urls: string[]): void
  loadPyodide?: (options: LoadOptions) => Promise<Pyodide>
}

/** Collects one output stream up to a limit: the start of stdout, which holds the observation, and the end of stderr. */
export class OutputCapture {
  private readonly decoder = new TextDecoder()
  private collected = ''

  constructor(
    private readonly limit: number,
    private readonly keep: 'head' | 'tail',
  ) {}

  write(buffer: Uint8Array) {
    this.append(this.decoder.decode(buffer, {stream: true}))
    return buffer.length
  }

  text() {
    this.append(this.decoder.decode())
    if (this.keep === 'head') return this.collected.slice(0, this.limit)
    return this.collected.slice(-this.limit)
  }

  private append(text: string) {
    if (this.keep === 'head') {
      if (this.collected.length < this.limit) this.collected += text.slice(0, this.limit - this.collected.length)
      return
    }
    this.collected += text
    if (this.collected.length > 2 * this.limit) this.collected = this.collected.slice(-this.limit)
  }
}

function describe(failure: unknown) {
  return String(failure).slice(0, MAX_DETAIL_CHARACTERS)
}

function blobUrl(files: RuntimeFiles, name: RuntimeFileName, type: string) {
  return URL.createObjectURL(new Blob([files[name]], {type}))
}

async function importModule(url: string): Promise<{default: unknown}> {
  return import(/* @vite-ignore */ url)
}

async function load(scope: WorkerScope, files: RuntimeFiles): Promise<Pyodide> {
  scope.importScripts(blobUrl(files, 'pyodide.js', 'text/javascript'))
  const loadPyodide = scope.loadPyodide
  if (loadPyodide === undefined) throw new Error('The Pyodide loader did not start.')
  const asm = await importModule(blobUrl(files, 'pyodide.asm.mjs', 'text/javascript'))
  const pyodide = await loadPyodide({
    indexURL: `${blobUrl(files, 'pyodide.asm.wasm', 'application/wasm')}#/`,
    stdLibURL: blobUrl(files, 'python_stdlib.zip', 'application/zip'),
    lockFileContents: new TextDecoder().decode(files['pyodide-lock.json']),
    createPyodideModule: asm.default,
    stdout: () => undefined,
    stderr: () => undefined,
  })
  pyodide.runPython(BOOTSTRAP)
  return pyodide
}

async function execute(pyodide: Pyodide, script: string, outputBytes: number): Promise<FromWorker> {
  const stdout = new OutputCapture(outputBytes, 'head')
  const stderr = new OutputCapture(outputBytes, 'tail')
  pyodide.setStdout({write: (buffer) => stdout.write(buffer)})
  pyodide.setStderr({write: (buffer) => stderr.write(buffer)})
  pyodide.FS.writeFile('check.py', script)
  const runCheck = pyodide.globals.get('run_check')
  try {
    const status = await runCheck.callPromising()
    return {type: 'exited', exit_status: Number(status), stdout: stdout.text(), stderr: stderr.text()}
  } finally {
    runCheck.destroy()
  }
}

export function startWorker(scope: WorkerScope) {
  let pyodide: Pyodide | null = null
  let used = false
  scope.onmessage = async (event) => {
    const message = event.data as {type?: unknown; files?: RuntimeFiles; script?: unknown; output_bytes?: unknown}
    if (message.type === 'load' && pyodide === null && message.files) {
      try {
        pyodide = await load(scope, message.files)
        scope.postMessage({type: 'loaded'})
      } catch (failure) {
        scope.postMessage({type: 'load_failed', detail: describe(failure)})
      }
      return
    }
    if (message.type === 'run' && pyodide !== null && !used && typeof message.script === 'string' && typeof message.output_bytes === 'number') {
      used = true
      try {
        scope.postMessage(await execute(pyodide, message.script, message.output_bytes))
      } catch (failure) {
        scope.postMessage({type: 'crashed', detail: describe(failure)})
      }
    }
  }
}
