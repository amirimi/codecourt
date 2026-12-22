import type {Me} from './types'

/**
 * Whether Google's One Tap prompt may be offered. It needs sign-in configured, a guest credential, and a browser
 * session that has not seen the prompt yet. A dismissal therefore also ends it for the session.
 */

export const GSI_SCRIPT = 'https://accounts.google.com/gsi/client'
const OFFERED_KEY = 'codecourt.one-tap-offered'

export function alreadyOffered() {
  try {
    return window.sessionStorage.getItem(OFFERED_KEY) !== null
  } catch {
    return true
  }
}

export function markOffered() {
  try {
    window.sessionStorage.setItem(OFFERED_KEY, '1')
  } catch {
    return
  }
}

export function oneTapClient(me: Me): string | null {
  if (me.owner.kind !== 'guest' || me.one_tap_client_id === null) return null
  if (alreadyOffered()) return null
  return me.one_tap_client_id
}
