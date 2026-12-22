import {useEffect, useRef} from 'react'

export const FOLLOW_INTERVAL_MS = 2000
export const FOLLOW_LIMIT = 30

/**
 * While CodeCourt is still reading a person's dependency files and counting their tags in the background, ask for the
 * topics again every two seconds, for sixty seconds at most, which is as long as the server lets that task run. The
 * caller keeps the person's choices once they make one.
 */
export function useFollowPendingRead(pending: boolean, refresh: () => void) {
  const asked = useRef(0)
  useEffect(() => {
    if (!pending || asked.current >= FOLLOW_LIMIT) return
    const timer = window.setInterval(() => {
      if (asked.current >= FOLLOW_LIMIT) {
        window.clearInterval(timer)
        return
      }
      asked.current += 1
      refresh()
    }, FOLLOW_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [pending, refresh])
}
