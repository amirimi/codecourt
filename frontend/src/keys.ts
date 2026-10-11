/** Whether a key press belongs to a form field, so page shortcuts leave it alone. */
export function typingInto(target: EventTarget | null) {
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  )
}
