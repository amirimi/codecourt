import {renderHook} from '@testing-library/react'
import {afterEach, describe, expect, it} from 'vitest'
import {HOME_TITLE, titled, useDocumentTitle} from './pageTitle'

afterEach(() => {
  document.title = ''
})

describe('page titles', () => {
  it('put the page first, drop authored backticks, and end with LiCode', () => {
    expect(titled('When should authentication survive a redirect?')).toBe('When should authentication survive a redirect? · LiCode')
    expect(titled('The answer now returns before `audit.write` completes. Is that safe?')).toBe(
      'The answer now returns before audit.write completes. Is that safe? · LiCode',
    )
  })

  it('give Home the pitch on its own', () => {
    expect(HOME_TITLE).toBe('LiCode: code review practice on real open-source changes')
  })

  it('set the tab once there is a title and keep the previous one while loading', () => {
    document.title = 'Journeys · LiCode'
    const {rerender} = renderHook<void, {title: string | null}>(({title}) => useDocumentTitle(title), {initialProps: {title: null}})
    expect(document.title).toBe('Journeys · LiCode')
    rerender({title: titled('Cancel cleanly')})
    expect(document.title).toBe('Cancel cleanly · LiCode')
    rerender({title: null})
    expect(document.title).toBe('Cancel cleanly · LiCode')
  })
})
