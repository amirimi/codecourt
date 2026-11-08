import {type RefObject, useEffect, useState} from 'react'

/**
 * Whether the marked element still sits below the bottom of the screen, so the reader has not reached it yet. It
 * starts true, so a long page never flashes its undocked form, and answers false where the browser has no
 * IntersectionObserver and while watching is off.
 */
export function useBelowView(ref: RefObject<HTMLElement | null>, watching: boolean) {
  const [below, setBelow] = useState(true)
  useEffect(() => {
    const element = ref.current
    if (!watching || !element || typeof IntersectionObserver === 'undefined') {
      setBelow(false)
      return
    }
    const observer = new IntersectionObserver(([entry]) => {
      setBelow(!entry.isIntersecting && entry.boundingClientRect.top > 0)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [ref, watching])
  return below
}
