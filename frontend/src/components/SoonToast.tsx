import {useEffect} from 'react'
import {XIcon} from '@primer/octicons-react'

const VISIBLE_MS = 5000

/** A short notice about something not released yet. It leaves by itself and never blocks the page. */
export function SoonToast({message, onDismiss}: {message: string; onDismiss: () => void}) {
  useEffect(() => {
    const timer = window.setTimeout(onDismiss, VISIBLE_MS)
    return () => window.clearTimeout(timer)
  }, [onDismiss])
  return (
    <div className="soon-toast" role="status">
      <span>{message}</span>
      <button type="button" className="soon-toast-close" aria-label="Dismiss" onClick={onDismiss}>
        <XIcon size={16} />
      </button>
    </div>
  )
}
