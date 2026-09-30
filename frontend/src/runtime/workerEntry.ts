import {startWorker, type WorkerScope} from './worker'

startWorker(globalThis as unknown as WorkerScope)
