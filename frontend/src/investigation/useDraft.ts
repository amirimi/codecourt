import {useEffect, useState} from 'react'

interface StoredDraft {
  text: string
  savedAt: string
}

export interface Draft {
  editing: boolean
  text: string
  stored: StoredDraft | null
  open: (source: string) => void
  resume: () => void
  change: (text: string) => void
  close: () => void
  discard: () => void
  saved: () => void
}

function storageKey(investigationId: string) {
  return `licode.draft.${investigationId}`
}

function readStored(investigationId: string): StoredDraft | null {
  try {
    const raw = window.localStorage.getItem(storageKey(investigationId))
    if (!raw) return null
    const parsed = JSON.parse(raw) as StoredDraft
    if (typeof parsed.text !== 'string' || typeof parsed.savedAt !== 'string') return null
    return parsed
  } catch {
    return null
  }
}

function writeStored(investigationId: string, draft: StoredDraft | null) {
  try {
    if (draft) window.localStorage.setItem(storageKey(investigationId), JSON.stringify(draft))
    else window.localStorage.removeItem(storageKey(investigationId))
  } catch {
    return
  }
}

/**
 * An edit that has not been saved as a snapshot. It survives reloads and leaving the page in this browser,
 * is labelled as unsaved wherever it appears, and never runs until it is saved.
 */
export function useDraft(investigationId: string | null, currentSource: string | null): Draft {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState('')
  const [stored, setStored] = useState<StoredDraft | null>(null)

  useEffect(() => {
    setEditing(false)
    if (!investigationId) {
      setStored(null)
      return
    }
    const found = readStored(investigationId)
    if (found && found.text === currentSource) {
      writeStored(investigationId, null)
      setStored(null)
      return
    }
    setStored(found)
  }, [investigationId])

  const dirty = editing && text !== currentSource

  useEffect(() => {
    if (!dirty) return
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  function persist(next: string) {
    if (!investigationId) return
    if (next === currentSource) {
      writeStored(investigationId, null)
      setStored(null)
      return
    }
    const draft = {text: next, savedAt: new Date().toISOString()}
    writeStored(investigationId, draft)
    setStored(draft)
  }

  return {
    editing,
    text,
    stored,
    open(source) {
      setText(stored?.text ?? source)
      setEditing(true)
    },
    resume() {
      if (stored) setText(stored.text)
      setEditing(true)
    },
    change(next) {
      setText(next)
      persist(next)
    },
    close() {
      setEditing(false)
    },
    discard() {
      if (investigationId) writeStored(investigationId, null)
      setStored(null)
      setEditing(false)
    },
    saved() {
      if (investigationId) writeStored(investigationId, null)
      setStored(null)
      setEditing(false)
    },
  }
}
