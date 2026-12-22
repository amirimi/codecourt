import type {Notice, SignInOutcome} from './types'

function connectRefusal(reason: 'taken' | 'other_connected'): Notice {
  switch (reason) {
    case 'taken':
      return {
        variant: 'warning',
        title: 'GitHub was not connected.',
        description: 'This GitHub account is already signed in to CodeCourt as someone else. Nothing changed.',
      }
    case 'other_connected':
      return {
        variant: 'warning',
        title: 'GitHub was not connected.',
        description: 'A different GitHub account is already connected. Disconnect it in Settings first.',
      }
  }
}

export function noticeForOutcome(outcome: SignInOutcome): Notice | null {
  switch (outcome.status) {
    case 'none':
      return null
    case 'cancelled':
      return {
        variant: 'info',
        title: 'Sign-in was cancelled.',
        description: 'Nothing changed.',
      }
    case 'failed':
      return {
        variant: 'critical',
        title: 'Sign-in did not complete.',
        description: 'Nothing changed. Try again.',
      }
    case 'signed_in':
      return null
    case 'connected':
      return {
        variant: 'success',
        title: `GitHub connected as @${outcome.login}.`,
        description: 'Either Google or GitHub now signs you in to this account.',
      }
    case 'connect_refused':
      return connectRefusal(outcome.reason)
  }
}

export const SESSION_ENDED: Notice = {
  variant: 'warning',
  title: 'Your sign-in ended.',
  description: 'This browser is a guest again. Sign in to reach your account’s work.',
}

export const IDENTITY_CHANGED: Notice = {
  variant: 'info',
  title: 'This tab now shows the current account.',
  description: 'You signed in or out in another tab, so anything still loading for the previous account was dropped.',
}
