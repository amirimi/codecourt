import {createFrameHost, type PortLike, type WorkerLike} from './frameHost'
import {isConnect, type FromFrame} from './protocol'

declare const WORKER_SOURCE: string

const workerUrl = URL.createObjectURL(new Blob([WORKER_SOURCE], {type: 'text/javascript'}))

function createWorker(): WorkerLike {
  const worker = new Worker(workerUrl)
  const adapter: WorkerLike = {
    onmessage: null,
    onerror: null,
    postMessage: (message) => worker.postMessage(message),
    terminate: () => worker.terminate(),
  }
  worker.onmessage = (event) => adapter.onmessage?.({data: event.data})
  worker.onerror = (event) => {
    event.preventDefault()
    adapter.onerror?.({message: event.message})
  }
  return adapter
}

function portOf(port: MessagePort): PortLike {
  const adapter: PortLike = {
    onmessage: null,
    postMessage: (message: FromFrame) => port.postMessage(message),
  }
  port.onmessage = (event) => adapter.onmessage?.({data: event.data})
  return adapter
}

const host = createFrameHost({
  createWorker,
  now: () => performance.now(),
  setTimer: (callback, ms) => window.setTimeout(callback, ms),
  clearTimer: (id) => window.clearTimeout(id),
})

window.addEventListener('message', (event) => {
  if (event.source !== window.parent || !isConnect(event.data) || event.ports.length !== 1) return
  host.connect(portOf(event.ports[0]))
})

window.parent.postMessage({type: 'ready'}, '*')
