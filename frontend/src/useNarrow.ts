import {useEffect, useState} from 'react'

const NARROW_QUERY = '(max-width: 767px)'
const WIDE_QUERY = '(min-width: 1024px)'

function matches(query: string) {
  return typeof window !== 'undefined' && window.matchMedia(query).matches
}

function useMediaQuery(query: string) {
  const [matched, setMatched] = useState(() => matches(query))
  useEffect(() => {
    const list = window.matchMedia(query)
    const update = () => setMatched(list.matches)
    update()
    list.addEventListener('change', update)
    return () => list.removeEventListener('change', update)
  }, [query])
  return matched
}

export function useNarrow() {
  return useMediaQuery(NARROW_QUERY)
}

/** Wide enough for the case workspace's rail, code and panel side by side. */
export function useWide() {
  return useMediaQuery(WIDE_QUERY)
}
