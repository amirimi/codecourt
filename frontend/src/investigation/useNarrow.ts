import {useEffect, useState} from 'react'

const NARROW_QUERY = '(max-width: 767px)'

function matches() {
  return typeof window !== 'undefined' && window.matchMedia(NARROW_QUERY).matches
}

export function useNarrow() {
  const [narrow, setNarrow] = useState(matches)
  useEffect(() => {
    const query = window.matchMedia(NARROW_QUERY)
    const update = () => setNarrow(query.matches)
    update()
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])
  return narrow
}
