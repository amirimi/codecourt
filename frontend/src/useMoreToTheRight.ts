import {useEffect, useRef, useState} from 'react'

/** Whether a scrolling row hides more of itself past its right edge, kept current as it scrolls or resizes. */
export function useMoreToTheRight() {
  const row = useRef<HTMLElement>(null)
  const [more, setMore] = useState(false)

  useEffect(() => {
    const element = row.current
    if (!element) return
    const measure = () => setMore(element.scrollLeft + element.clientWidth < element.scrollWidth - 1)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    element.addEventListener('scroll', measure, {passive: true})
    return () => {
      observer.disconnect()
      element.removeEventListener('scroll', measure)
    }
  }, [])

  return {row, more}
}
