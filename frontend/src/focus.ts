import {useEffect, useRef, useState} from 'react'

/** A ref that takes focus when ready turns true. */
export function useFocusWhen<T extends HTMLElement>(ready: boolean) {
  const ref = useRef<T>(null)
  useEffect(() => {
    if (ready) ref.current?.focus()
  }, [ready])
  return ref
}

/**
 * Whether Submit should take focus: once a signed-in learner's prepared answer is restored after the redirect, or once
 * One Tap signs a guest in on the page while an answer is ready. Restored is true when the screen mounts with one, and
 * the setter marks one restored later.
 */
export function useSubmitFocus(guest: boolean, ready: boolean, restored = false) {
  const [due, setDue] = useState(restored)
  const wasGuest = useRef(guest)
  useEffect(() => {
    if (wasGuest.current && !guest && ready) setDue(true)
    wasGuest.current = guest
  }, [guest])
  return [due && !guest, setDue] as const
}
