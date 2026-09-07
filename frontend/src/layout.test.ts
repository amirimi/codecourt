import {describe, expect, it} from 'vitest'
import {isToolRoute, routeRegisterClass} from './layout'

describe('page shell route registers', () => {
  it('keeps review and inline reflection routes in the tool register', () => {
    expect(isToolRoute('/items/example-change')).toBe(true)
    expect(isToolRoute('/items/example-change/why')).toBe(true)
    expect(routeRegisterClass('/items/example-change/why')).toBe('register-tool')
  })

  it('uses the editorial voice register only for outcome and personal pages', () => {
    expect(routeRegisterClass('/archive')).toBe('register-publication')
    expect(routeRegisterClass('/personal')).toBe('register-publication register-voice')
    expect(routeRegisterClass('/items/example-change/reveal')).toBe('register-publication register-voice')
  })
})
