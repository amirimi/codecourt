import {renderHook} from '@testing-library/react'
import {afterEach, describe, expect, it} from 'vitest'
import {HOME_TITLE, titled, useDocumentTitle} from './pageTitle'

afterEach(() => {
  document.title = ''
})

describe('page titles', () => {
  it('put the page first, drop authored backticks, and end with CodeCourt', () => {
    expect(titled('When should authentication survive a redirect?')).toBe('When should authentication survive a redirect? · CodeCourt')
    expect(titled('The answer now returns before `audit.write` completes. Is that safe?')).toBe(
      'The answer now returns before audit.write completes. Is that safe? · CodeCourt',
    )
  })

  it('give Home the pitch on its own', () => {
    expect(HOME_TITLE).toBe('CodeCourt · Code review practice on real open-source changes')
  })

  it('set the tab once there is a title and keep the previous one while loading', () => {
    document.title = 'Journeys · CodeCourt'
    const {rerender} = renderHook<void, {title: string | null}>(({title}) => useDocumentTitle(title), {initialProps: {title: null}})
    expect(document.title).toBe('Journeys · CodeCourt')
    rerender({title: titled('Cancel cleanly')})
    expect(document.title).toBe('Cancel cleanly · CodeCourt')
    rerender({title: null})
    expect(document.title).toBe('Cancel cleanly · CodeCourt')
  })
})
