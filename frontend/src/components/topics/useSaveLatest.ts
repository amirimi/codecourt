import {useRef, useState} from 'react'

interface Held<T> {
  value: T
}

interface Queue<T> {
  flying: boolean
  waiting: Held<T> | null
  latest: Held<T> | null
}

/**
 * Saves a value as soon as it changes, one request at a time, so an older value can never arrive after a newer one. A
 * value given while a request is in flight waits, and a later one replaces it. A failure stays reported until a later
 * request succeeds. Sending goes on after the screen that started it has gone.
 */
export function useSaveLatest<T>(send: (value: T) => Promise<void>) {
  const [failed, setFailed] = useState(false)
  const queue = useRef<Queue<T>>({flying: false, waiting: null, latest: null})

  async function drain() {
    const state = queue.current
    if (state.flying) return
    state.flying = true
    while (state.waiting !== null) {
      const {value} = state.waiting
      state.waiting = null
      try {
        await send(value)
        setFailed(false)
      } catch {
        setFailed(true)
      }
    }
    state.flying = false
  }

  function save(value: T) {
    const held = {value}
    queue.current.waiting = held
    queue.current.latest = held
    void drain()
  }

  function retry() {
    const {latest} = queue.current
    if (latest !== null) save(latest.value)
  }

  return {save, retry, failed}
}
