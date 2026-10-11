import {useEffect, useState} from 'react'
import {Dialog} from '@primer/react'
import {KeybindingHint} from '@primer/react/experimental'
import {typingInto} from '../keys'

const SHORTCUTS: Array<{keys: string[]; action: string}> = [
  {keys: ['1', '2', '3'], action: 'Choose an answer'},
  {keys: ['Mod+Enter'], action: 'Submit'},
  {keys: ['[', ']'], action: 'Switch between the change and its context'},
]

/** Keyboard help, opened with `?` from any page, the way GitHub offers it. */
export function ShortcutsDialog() {
  const [open, setOpen] = useState(false)

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== '?' || event.altKey || event.ctrlKey || event.metaKey || typingInto(event.target)) return
      event.preventDefault()
      setOpen(true)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [])

  if (!open) return null
  return (
    <Dialog title="Keyboard shortcuts" width="medium" onClose={() => setOpen(false)}>
      <dl className="shortcut-list">
        {SHORTCUTS.map((shortcut) => (
          <div key={shortcut.action} className="shortcut-row">
            <dt>
              {shortcut.keys.map((keys) => (
                <KeybindingHint key={keys} keys={keys} />
              ))}
            </dt>
            <dd>{shortcut.action}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  )
}
