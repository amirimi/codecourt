import {useEffect, useRef, type KeyboardEvent} from 'react'
import {Button, Stack} from '@primer/react'
import {KeybindingHint} from '@primer/react/experimental'

interface Props {
  value: string
  error: string
  saving: boolean
  onChange: (value: string) => void
  onCancel: () => void
  onSave: () => void
}

const INDENT = '    '

export function SourceEditor({value, error, saving, onChange, onCancel, onSave}: Props) {
  const area = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    area.current?.focus()
  }, [])

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Escape') {
      event.preventDefault()
      onCancel()
      return
    }
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault()
      onSave()
      return
    }
    if (event.key === 'Tab' && !event.shiftKey) {
      event.preventDefault()
      const target = event.currentTarget
      const {selectionStart, selectionEnd} = target
      const next = value.slice(0, selectionStart) + INDENT + value.slice(selectionEnd)
      onChange(next)
      requestAnimationFrame(() => {
        target.selectionStart = selectionStart + INDENT.length
        target.selectionEnd = selectionStart + INDENT.length
      })
    }
  }

  return (
    <div className="source-editor">
      <textarea
        ref={area}
        value={value}
        spellCheck={false}
        aria-label="Edit run_request"
        aria-describedby="source-editor-help source-editor-error"
        rows={Math.max(9, value.split('\n').length + 1)}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="source-editor-foot">
        <p className="note" id="source-editor-help">
          Saving makes a new snapshot. Runs on the old one stay, marked as earlier evidence. Only a small subset of Python
          runs here, inside the check harness.
        </p>
        <Stack direction="horizontal" gap="condensed" wrap="wrap">
          <Button size="small" variant="primary" loading={saving} onClick={onSave}>
            Save snapshot <KeybindingHint keys="Mod+Enter" />
          </Button>
          <Button size="small" variant="invisible" disabled={saving} onClick={onCancel}>
            Cancel <KeybindingHint keys="Escape" />
          </Button>
        </Stack>
      </div>
      <p className="form-status source-editor-error" id="source-editor-error" role="status">
        {error}
      </p>
    </div>
  )
}
