import {describe, expect, it} from 'vitest'
import {activeSection, isToolRoute, routeRegisterClass} from './layout'

describe('page shell route registers', () => {
  it('keeps the case page, where the outcome now appears, in the tool register', () => {
    expect(isToolRoute('/cases/example-change')).toBe(true)
    expect(isToolRoute('/cases/example-change/why')).toBe(false)
  })

  it('keeps the investigation workbench and a kept check in the tool register', () => {
    expect(routeRegisterClass('/investigate/inference-request-cancellation')).toBe('register-tool')
    expect(routeRegisterClass('/checks/3f2a')).toBe('register-tool')
    expect(routeRegisterClass('/checks')).toBe('register-publication')
  })

  it('puts a case in the tool register and the journey page in the publication register', () => {
    expect(routeRegisterClass('/cases/shield-keeps-worker')).toBe('register-tool')
    expect(routeRegisterClass('/journeys/cancel-cleanly')).toBe('register-publication')
  })

  it('speaks in the publication register everywhere the product speaks after a call', () => {
    expect(routeRegisterClass('/')).toBe('register-publication')
    expect(routeRegisterClass('/journeys')).toBe('register-publication')
    expect(routeRegisterClass('/patterns')).toBe('register-publication')
  })

  it('marks one navigation section for every nested route', () => {
    expect(activeSection('/')).toBeNull()
    expect(activeSection('/journeys')).toBe('journeys')
    expect(activeSection('/journeys/cancel-cleanly')).toBe('journeys')
    expect(activeSection('/cases/taskgroup-batch')).toBe('journeys')
    expect(activeSection('/investigate')).toBe('investigate')
    expect(activeSection('/investigate/tenant-profile-cache')).toBe('investigate')
    expect(activeSection('/history')).toBe('history')
    expect(activeSection('/patterns')).toBe('history')
    expect(activeSection('/checks/3f2a')).toBe('history')
    expect(activeSection('/team')).toBeNull()
    expect(activeSection('/settings')).toBe('settings')
    expect(activeSection('/nowhere')).toBeNull()
  })
})
