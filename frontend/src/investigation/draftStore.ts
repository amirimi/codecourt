/**
 * Unsaved drafts in this browser's local storage, one per owner and investigation. They never reach the server.
 * Keys are `licode.draft.<owner>.<investigation>`. A key without an owner was written before accounts existed,
 * and it moves to the first owner that opens its investigation, since only that owner can open it.
 */

export interface StoredDraft {
  text: string
  savedAt: string
}

const PREFIX = 'licode.draft.'

function ownedKey(ownerRef: string, investigationId: string) {
  return `${PREFIX}${ownerRef}.${investigationId}`
}

function legacyKey(investigationId: string) {
  return `${PREFIX}${investigationId}`
}

function parse(raw: string | null): StoredDraft | null {
  if (!raw) return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null || !('text' in parsed) || !('savedAt' in parsed)) return null
    if (typeof parsed.text !== 'string' || typeof parsed.savedAt !== 'string') return null
    return {text: parsed.text, savedAt: parsed.savedAt}
  } catch {
    return null
  }
}

function storedKeys() {
  try {
    const keys: string[] = []
    for (let index = 0; index < window.localStorage.length; index += 1) {
      const key = window.localStorage.key(index)
      if (key !== null && key.startsWith(PREFIX)) keys.push(key)
    }
    return keys
  } catch {
    return []
  }
}

export function readDraft(ownerRef: string, investigationId: string): StoredDraft | null {
  try {
    return parse(window.localStorage.getItem(ownedKey(ownerRef, investigationId)))
  } catch {
    return null
  }
}

export function writeDraft(ownerRef: string, investigationId: string, draft: StoredDraft | null) {
  try {
    if (draft) window.localStorage.setItem(ownedKey(ownerRef, investigationId), JSON.stringify(draft))
    else window.localStorage.removeItem(ownedKey(ownerRef, investigationId))
  } catch {
    return
  }
}

export function adoptLegacyDraft(ownerRef: string, investigationId: string) {
  try {
    const legacy = window.localStorage.getItem(legacyKey(investigationId))
    if (legacy === null) return
    if (window.localStorage.getItem(ownedKey(ownerRef, investigationId)) === null) {
      window.localStorage.setItem(ownedKey(ownerRef, investigationId), legacy)
    }
    window.localStorage.removeItem(legacyKey(investigationId))
  } catch {
    return
  }
}

export function ownerDrafts(ownerRef: string) {
  const prefix = `${PREFIX}${ownerRef}.`
  return storedKeys()
    .filter((key) => key.startsWith(prefix))
    .map((key) => key.slice(prefix.length))
}

export function forgetOwnerDrafts(ownerRef: string) {
  for (const investigationId of ownerDrafts(ownerRef)) writeDraft(ownerRef, investigationId, null)
}

/** After a guest's work merges into an account, its drafts follow the investigations they belong to. */
export function moveOwnerDrafts(fromRef: string, toRef: string) {
  for (const investigationId of ownerDrafts(fromRef)) {
    const draft = readDraft(fromRef, investigationId)
    if (draft && readDraft(toRef, investigationId) === null) writeDraft(toRef, investigationId, draft)
    writeDraft(fromRef, investigationId, null)
  }
}
