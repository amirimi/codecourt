import {useEffect, useRef, type KeyboardEvent} from 'react'
import {Button, Stack} from '@primer/react'
import {KeybindingHint} from '@primer/react/experimental'
import {QuestionIcon} from '@primer/octicons-react'
import {Detail} from '../Detail'

interface Props {
  value: string
  error: string
  saving: boolean
  onChange: (value: string) => void
  onClose: () => void
  onDiscard: () => void
  onSave: () => void
}

const INDENT = '    '

export function SourceEditor({value, error, saving, onChange, onClose, onDiscard, onSave}: Props) {
  const area = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    area.current?.focus()
  }, [])

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Escape') {
      event.preventDefault()
      onClose()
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
      <p className="draft-label mono">Draft · not saved · not run</p>
      <textarea
        ref={area}
        value={value}
        spellCheck={false}
        aria-label="Edit the reviewed function"
        aria-describedby="source-editor-error"
        rows={Math.max(9, value.split('\n').length + 1)}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="source-editor-foot">
        <Detail icon={QuestionIcon} label="Help">
          <p className="note">
            The draft stays in this browser until you save or discard it. Saving makes a new snapshot, and runs on the
            old one stay as earlier evidence. Only a small subset of Python runs here.
          </p>
        </Detail>
        <Stack direction="horizontal" gap="condensed" wrap="wrap">
          <Button size="small" variant="primary" loading={saving} onClick={onSave}>
            Save snapshot <KeybindingHint keys="Mod+Enter" />
          </Button>
          <Button size="small" variant="invisible" disabled={saving} onClick={onClose}>
            Close <KeybindingHint keys="Escape" />
          </Button>
          <Button size="small" variant="invisible" disabled={saving} onClick={onDiscard}>
            Discard draft
          </Button>
        </Stack>
      </div>
      <p className="form-status source-editor-error" id="source-editor-error" role="status">
        {error}
      </p>
    </div>
  )
}
