import {describe, expect, it} from 'vitest'
import type {Account} from './types'
import {RETURN_LIMIT, destinationLabel, isWelcome, safeNext, welcomePath, welcomeSteps} from './welcome'

function account(providers: Account['providers']): Account {
  return {email: null, name: null, picture_url: null, providers, github: null, onboarded: false}
}

describe('where the wizard returns', () => {
  it('keeps a same-origin page with its query', () => {
    expect(safeNext('/cases/redirect-auth-root-uri?view=tests')).toBe('/cases/redirect-auth-root-uri?view=tests')
  })

  it.each([
    [null],
    ['https://elsewhere.test/'],
    ['//elsewhere.test/'],
    ['/\\elsewhere.test'],
    ['/api/me'],
    ['/welcome/topics'],
    ['/welcome'],
    ['cases/x'],
    ['/cases/x\u0000'],
  ])('sends %s to Home', (value) => {
    expect(safeNext(value)).toBe('/')
  })
})

describe('the steps an account sees', () => {
  it('offers GitHub to an account that signed up with Google, before and after it connects', () => {
    expect(welcomeSteps(account(['google']), true)).toEqual(['github', 'topics'])
    expect(welcomeSteps(account(['google', 'github']), true)).toEqual(['github', 'topics'])
  })

  it('skips GitHub for an account that signed up with it, or when GitHub is not configured', () => {
    expect(welcomeSteps(account(['github']), true)).toEqual(['topics'])
    expect(welcomeSteps(account(['google']), false)).toEqual(['topics'])
  })
})

describe('a step address', () => {
  it('carries the page to return to, or nothing for Home', () => {
    expect(welcomePath('topics', '/cases/x')).toBe('/welcome/topics?next=%2Fcases%2Fx')
    expect(welcomePath('github', '/')).toBe('/welcome/github')
  })

  it('drops a return page that would push the address past what sign-in accepts', () => {
    const long = `/archive?q=${'a'.repeat(RETURN_LIMIT)}`
    expect(welcomePath('topics', long)).toBe('/welcome/topics')
  })
})

describe('the finishing button', () => {
  it('names where it goes', () => {
    expect(destinationLabel('/')).toBe('Go to Home')
    expect(destinationLabel('/cases/redirect-auth-root-uri')).toBe('Back to the case')
    expect(destinationLabel('/items/some-change')).toBe('Back to the case')
    expect(destinationLabel('/investigate/tenant-profile-cache')).toBe('Back to the case')
    expect(destinationLabel('/archive')).toBe('Continue')
  })
})

describe('a wizard page', () => {
  it('is any address under the wizard, with or without a return page', () => {
    expect(isWelcome('/welcome/topics?next=%2Fcases%2Fx')).toBe(true)
    expect(isWelcome('/welcome')).toBe(true)
    expect(isWelcome('/welcomes')).toBe(false)
    expect(isWelcome('/settings/connections')).toBe(false)
  })
})
