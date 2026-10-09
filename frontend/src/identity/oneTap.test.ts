import {afterEach, describe, expect, it} from 'vitest'
import {markOffered, oneTapClient} from './oneTap'
import type {Me} from './types'

const guest: Me = {
  owner: {ref: 'g1', kind: 'guest'},
  account: null,
  csrf_token: 't',
  sign_in_available: true,
  github_available: false,
  one_tap_client_id: 'client-1',
  guest_work: null,
  notice: null,
}

afterEach(() => window.sessionStorage.clear())

describe('offering One Tap', () => {
  it('offers a guest the configured client once per browser session', () => {
    expect(oneTapClient(guest)).toBe('client-1')
    markOffered()
    expect(oneTapClient(guest)).toBeNull()
  })

  it('never offers it to an account or where sign-in is not configured', () => {
    expect(oneTapClient({...guest, owner: {ref: 'a1', kind: 'account'}})).toBeNull()
    expect(oneTapClient({...guest, one_tap_client_id: null})).toBeNull()
  })
})
