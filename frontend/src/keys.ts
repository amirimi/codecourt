const NOT_TYPED = new Set(['radio', 'checkbox', 'button', 'submit', 'reset'])

/** Whether a key press belongs to a field that takes text, so page shortcuts leave it alone. A radio takes none. */
export function typingInto(target: EventTarget | null) {
  if (target instanceof HTMLInputElement) return !NOT_TYPED.has(target.type)
  return target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement
}
