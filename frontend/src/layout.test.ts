import {describe, expect, it} from 'vitest'
import {isToolRoute, routeRegisterClass} from './layout'

describe('page shell route registers', () => {
  it('keeps the case page and its inline reflection in the tool register', () => {
    expect(isToolRoute('/items/example-change')).toBe(true)
    expect(isToolRoute('/items/example-change/why')).toBe(true)
    expect(routeRegisterClass('/items/example-change/why')).toBe('register-tool')
  })

  it('speaks in the publication register everywhere the product speaks after a call', () => {
    expect(routeRegisterClass('/')).toBe('register-publication')
    expect(routeRegisterClass('/archive')).toBe('register-publication')
    expect(routeRegisterClass('/patterns')).toBe('register-publication')
    expect(routeRegisterClass('/team')).toBe('register-publication')
    expect(routeRegisterClass('/items/example-change/reveal')).toBe('register-publication')
    expect(routeRegisterClass('/items/example-change/carry')).toBe('register-publication')
  })
})
