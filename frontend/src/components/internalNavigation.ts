import type {MouseEvent} from 'react'
import {useNavigate} from 'react-router-dom'

/** Follow a plain click inside the app and leave a modified one, such as opening a new tab, to the browser. */
export function useInternalNavigation(to: string) {
  const navigate = useNavigate()
  return (event: MouseEvent) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    navigate(to)
  }
}
