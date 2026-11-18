import {describe, expect, it} from 'vitest'
import {typingInto} from './keys'

function input(type: string) {
  const element = document.createElement('input')
  element.type = type
  return element
}

describe('page shortcuts and fields', () => {
  it('leaves keys to a field that takes text', () => {
    expect(typingInto(input('text'))).toBe(true)
    expect(typingInto(document.createElement('textarea'))).toBe(true)
  })

  it('keeps number keys working while a direction has focus', () => {
    expect(typingInto(input('radio'))).toBe(false)
    expect(typingInto(input('checkbox'))).toBe(false)
    expect(typingInto(document.createElement('button'))).toBe(false)
    expect(typingInto(null)).toBe(false)
  })
})
