import {useEffect} from 'react'
import {requestIdentity} from '../api'
import {recordStep} from '../interactions'
import {GSI_SCRIPT, markOffered, oneTapClient} from './oneTap'
import type {Claim, Me} from './types'

interface Notification {
  getMomentType?: () => string
  getDismissedReason?: () => string
}

interface GoogleIdentity {
  initialize: (options: {
    client_id: string
    nonce: string
    callback: (response: {credential: string}) => void
    cancel_on_tap_outside: boolean
    use_fedcm_for_prompt: boolean
    itp_support: boolean
  }) => void
  prompt: (listener?: (notification: Notification) => void) => void
}

declare global {
  interface Window {
    google?: {accounts: {id: GoogleIdentity}}
  }
}

export interface OneTapResult {
  me: Me
  claim: Claim
}

function loadScript(): Promise<GoogleIdentity> {
  return new Promise((resolve, reject) => {
    if (window.google) {
      resolve(window.google.accounts.id)
      return
    }
    const script = document.createElement('script')
    script.src = GSI_SCRIPT
    script.async = true
    script.onload = () => {
      if (window.google) resolve(window.google.accounts.id)
      else reject(new Error('Google Identity Services did not load.'))
    }
    script.onerror = () => reject(new Error('Google Identity Services did not load.'))
    document.head.append(script)
  })
}

function dismissed(notification: Notification) {
  if (notification.getMomentType?.() !== 'dismissed') return false
  return notification.getDismissedReason?.() !== 'credential_returned'
}

/** Offer Google's One Tap prompt once per browser session to a guest, and sign in without leaving the page. */
export function OneTap({me, onSignedIn}: {me: Me; onSignedIn: (result: OneTapResult) => void}) {
  const clientId = oneTapClient(me)

  useEffect(() => {
    if (clientId === null) return
    markOffered()
    let current = true
    Promise.all([loadScript(), requestIdentity<{nonce: string}>('/api/auth/one-tap')])
      .then(([google, {nonce}]) => {
        if (!current) return
        google.initialize({
          client_id: clientId,
          nonce,
          cancel_on_tap_outside: false,
          use_fedcm_for_prompt: true,
          itp_support: true,
          callback: ({credential}) => {
            requestIdentity<OneTapResult>('/api/auth/one-tap', {method: 'POST', body: JSON.stringify({credential})})
              .then(onSignedIn)
              .catch(() => undefined)
          },
        })
        recordStep('one_tap_shown')
        google.prompt((notification) => {
          if (dismissed(notification)) recordStep('one_tap_dismissed')
        })
      })
      .catch(() => undefined)
    return () => {
      current = false
    }
  }, [clientId])

  return null
}
