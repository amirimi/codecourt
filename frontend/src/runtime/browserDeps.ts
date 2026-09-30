import type {ControllerDeps, FrameConnection} from './controller'
import {RUNTIME, isFrameReady, type RuntimeFileName} from './protocol'

const FRAME_URL = '/runtime/frame.html'
const FRAME_START_MS = 15_000

function supported() {
  const suspending = typeof WebAssembly === 'object' && 'Suspending' in WebAssembly
  return suspending && typeof Worker === 'function' && typeof crypto?.subtle?.digest === 'function'
}

async function fetchFile(name: RuntimeFileName, received: (bytes: number) => void): Promise<ArrayBuffer> {
  const response = await fetch(`/runtime/pyodide/${RUNTIME.version}/${name}`, {credentials: 'omit'})
  if (!response.ok || response.body === null) throw new Error(`${name} could not be downloaded (${response.status}).`)
  const reader = response.body.getReader()
  const chunks: Uint8Array[] = []
  let length = 0
  for (;;) {
    const {done, value} = await reader.read()
    if (done) break
    chunks.push(value)
    length += value.length
    received(value.length)
  }
  const bytes = new Uint8Array(length)
  let offset = 0
  for (const chunk of chunks) {
    bytes.set(chunk, offset)
    offset += chunk.length
  }
  return bytes.buffer
}

async function digest(bytes: ArrayBuffer) {
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
  return Array.from(hash, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

/** Adds the sandboxed frame, waits for its ready message, and gives it the one port every later message uses. */
function mountFrame(): Promise<FrameConnection> {
  return new Promise((resolve, reject) => {
    const frame = document.createElement('iframe')
    frame.setAttribute('sandbox', 'allow-scripts')
    frame.setAttribute('aria-hidden', 'true')
    frame.tabIndex = -1
    frame.title = 'Python runner'
    frame.className = 'runtime-frame'
    frame.src = FRAME_URL
    const giveUp = window.setTimeout(() => {
      window.removeEventListener('message', onMessage)
      frame.remove()
      reject(new Error('The runner frame did not start.'))
    }, FRAME_START_MS)
    function onMessage(event: MessageEvent) {
      const target = frame.contentWindow
      if (target === null || event.source !== target || !isFrameReady(event.data)) return
      window.removeEventListener('message', onMessage)
      window.clearTimeout(giveUp)
      const channel = new MessageChannel()
      const connection: FrameConnection = {
        onmessage: null,
        send: (message, transfer) => channel.port1.postMessage(message, transfer),
        close: () => {
          channel.port1.close()
          frame.remove()
        },
      }
      channel.port1.onmessage = (message) => connection.onmessage?.(message.data)
      target.postMessage({type: 'connect'}, '*', [channel.port2])
      resolve(connection)
    }
    window.addEventListener('message', onMessage)
    document.body.append(frame)
  })
}

export function browserDeps(): ControllerDeps {
  return {
    supported,
    fetchFile,
    digest,
    mountFrame,
    setTimer: (callback, ms) => window.setTimeout(callback, ms),
    clearTimer: (id) => window.clearTimeout(id),
    randomId: () => crypto.randomUUID(),
  }
}
