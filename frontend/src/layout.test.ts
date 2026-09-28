import {describe, expect, it} from 'vitest'
import {activeSection, isToolRoute, routeRegisterClass} from './layout'

describe('page shell route registers', () => {
  it('keeps the case page and its inline reflection in the tool register', () => {
    expect(isToolRoute('/items/example-change')).toBe(true)
    expect(isToolRoute('/items/example-change/why')).toBe(true)
    expect(routeRegisterClass('/items/example-change/why')).toBe('register-tool')
  })

  it('keeps the investigation workbench and a kept check in the tool register', () => {
    expect(routeRegisterClass('/investigate/inference-request-cancellation')).toBe('register-tool')
    expect(routeRegisterClass('/checks/3f2a')).toBe('register-tool')
    expect(routeRegisterClass('/checks')).toBe('register-publication')
  })

  it('speaks in the publication register everywhere the product speaks after a call', () => {
    expect(routeRegisterClass('/')).toBe('register-publication')
    expect(routeRegisterClass('/archive')).toBe('register-publication')
    expect(routeRegisterClass('/patterns')).toBe('register-publication')
    expect(routeRegisterClass('/team')).toBe('register-publication')
    expect(routeRegisterClass('/items/example-change/reveal')).toBe('register-publication')
    expect(routeRegisterClass('/items/example-change/carry')).toBe('register-publication')
  })

  it('marks one navigation section for every nested route', () => {
    expect(activeSection('/')).toBe('home')
    expect(activeSection('/archive')).toBe('practice')
    expect(activeSection('/items/grpc-xds-cache-retention/reveal')).toBe('practice')
    expect(activeSection('/investigate')).toBe('investigate')
    expect(activeSection('/investigate/tenant-profile-cache')).toBe('investigate')
    expect(activeSection('/history')).toBe('history')
    expect(activeSection('/patterns')).toBe('history')
    expect(activeSection('/checks/3f2a')).toBe('history')
    expect(activeSection('/team')).toBe('team')
    expect(activeSection('/settings')).toBe('settings')
    expect(activeSection('/nowhere')).toBeNull()
  })
})
