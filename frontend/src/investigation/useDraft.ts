import {useEffect, useRef, useState} from 'react'
import {adoptLegacyDraft, readDraft, writeDraft, type StoredDraft} from './draftStore'

interface Editor {
  ownerRef: string
  investigationId: string
  revision: number
  text: string
}

interface Shown {
  ownerRef: string | null
  investigationId: string | null
}

export interface Submission {
  ownerRef: string
  investigationId: string
  revision: number
  text: string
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
  submission: () => Submission | null
  saved: (submission: Submission) => void
}

/**
 * An edit that has not been saved as a snapshot. It survives reloads and leaving the page in this browser,
 * belongs to the owner who wrote it, is labelled as unsaved wherever it appears, and never runs until it is saved.
 * Every change to the open editor is a new revision. A completed save clears only the draft it submitted, so text
 * typed while it was pending stays as unsaved work against the new snapshot.
 */
export function useDraft(ownerRef: string | null, investigationId: string | null, currentSource: string | null): Draft {
  const [editor, setEditorState] = useState<Editor | null>(null)
  const [stored, setStored] = useState<StoredDraft | null>(null)
  const editorRef = useRef<Editor | null>(null)
  const shownRef = useRef<Shown>({ownerRef, investigationId})
  const revisions = useRef(0)

  function setEditor(next: Editor | null) {
    editorRef.current = next
    setEditorState(next)
  }

  function edit(text: string) {
    if (!ownerRef || !investigationId) return
    revisions.current += 1
    setEditor({ownerRef, investigationId, revision: revisions.current, text})
  }

  function shows(owner: string, id: string) {
    return shownRef.current.ownerRef === owner && shownRef.current.investigationId === id
  }

  function record(owner: string, id: string, text: string, baseline: string | null) {
    let draft: StoredDraft | null = null
    if (text !== baseline) draft = {text, savedAt: new Date().toISOString()}
    writeDraft(owner, id, draft)
    if (shows(owner, id)) setStored(draft)
  }

  function forget(owner: string, id: string) {
    writeDraft(owner, id, null)
    if (shows(owner, id)) setStored(null)
  }

  useEffect(() => {
    shownRef.current = {ownerRef, investigationId}
    setEditor(null)
    if (!ownerRef || !investigationId) {
      setStored(null)
      return
    }
    adoptLegacyDraft(ownerRef, investigationId)
    const found = readDraft(ownerRef, investigationId)
    if (found && found.text === currentSource) {
      writeDraft(ownerRef, investigationId, null)
      setStored(null)
      return
    }
    setStored(found)
  }, [ownerRef, investigationId])

  let active: Editor | null = null
  if (editor !== null && editor.ownerRef === ownerRef && editor.investigationId === investigationId) active = editor
  const dirty = active !== null && active.text !== currentSource

  useEffect(() => {
    if (!dirty) return
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  return {
    editing: active !== null,
    text: active?.text ?? '',
    stored,
    open(source) {
      edit(stored?.text ?? source)
    },
    resume() {
      if (stored) edit(stored.text)
    },
    change(next) {
      if (!ownerRef || !investigationId) return
      edit(next)
      record(ownerRef, investigationId, next, currentSource)
    },
    close() {
      setEditor(null)
    },
    discard() {
      if (ownerRef && investigationId) forget(ownerRef, investigationId)
      setEditor(null)
    },
    submission() {
      if (active === null) return null
      return {
        ownerRef: active.ownerRef,
        investigationId: active.investigationId,
        revision: active.revision,
        text: active.text,
      }
    },
    saved(submission) {
      const {ownerRef: owner, investigationId: id} = submission
      if (readDraft(owner, id)?.text === submission.text) forget(owner, id)
      const now = editorRef.current
      if (now === null || now.ownerRef !== owner || now.investigationId !== id) return
      if (now.revision === submission.revision) {
        setEditor(null)
        return
      }
      record(owner, id, now.text, submission.text)
    },
  }
}
