import {useEffect, useRef} from 'react'

export const FOLLOW_INTERVAL_MS = 2000
export const FOLLOW_LIMIT = 10

/**
 * While LiCode is still reading a person's dependency files in the background, ask for the topics again every two
 * seconds, for twenty seconds at most. The caller keeps the person's choices, so new topics only appear.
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
