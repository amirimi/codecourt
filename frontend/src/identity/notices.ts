import {listed} from '../text'
import type {Claim, Notice, SignInOutcome, Work} from './types'

function count(value: number, one: string, many: string) {
  if (value === 1) return `1 ${one}`
  return `${value} ${many}`
}

function workParts(work: Work) {
  const parts: string[] = []
  if (work.practice_calls > 0) parts.push(count(work.practice_calls, 'practice call', 'practice calls'))
  if (work.investigations > 0) parts.push(count(work.investigations, 'investigation', 'investigations'))
  if (work.kept_checks > 0) parts.push(count(work.kept_checks, 'kept check', 'kept checks'))
  return parts
}

export function describeWork(work: Work) {
  return listed(workParts(work)) || 'no saved work'
}

/** What a guest would lose track of by signing in without keeping: saved work, and drafts kept only here. */
export function describeHoldings(work: Work | null, drafts: number) {
  const parts: string[] = []
  if (work !== null) parts.push(...workParts(work))
  if (drafts > 0) parts.push(count(drafts, 'unsaved draft', 'unsaved drafts'))
  return listed(parts)
}

/** What a sign-in did to the work in this browser, or null when it moved, dropped and refused nothing. */
function claimDescription(claim: Claim) {
  switch (claim.mode) {
    case 'attached':
    case 'merged': {
      const sentences: string[] = []
      if (claim.moved !== null && workParts(claim.moved).length > 0) {
        sentences.push(`Moved into your account from this browser: ${describeWork(claim.moved)}.`)
      }
      const dropped: string[] = []
      if (claim.dropped_practice_calls > 0) {
        dropped.push(count(claim.dropped_practice_calls, 'practice call', 'practice calls'))
      }
      if (claim.dropped_carries > 0) dropped.push(count(claim.dropped_carries, 'carry', 'carries'))
      if (dropped.length > 0) {
        sentences.push(`${dropped.join(' and ')} overlapped work already in your account, so your account's versions were kept.`)
      }
      if (sentences.length === 0) return null
      return sentences.join(' ')
    }
    case 'claimed_elsewhere':
      return 'The work in this browser had already been added to another account, so it was not added again.'
    case 'over_limit':
      return 'Your account holds close to the most work LiCode keeps per person, so the work in this browser was not added. It stays here as a guest and comes back when you sign out.'
    case 'none':
    case 'declined':
    case 'already_claimed':
      return null
  }
}

function connectRefusal(reason: 'taken' | 'other_connected'): Notice {
  switch (reason) {
    case 'taken':
      return {
        variant: 'warning',
        title: 'GitHub was not connected.',
        description: 'This GitHub account is already signed in to LiCode as someone else. Nothing changed.',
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
        description: 'Nothing changed. Your work and unsaved drafts are still in this browser.',
      }
    case 'failed':
      return {
        variant: 'critical',
        title: 'Sign-in did not complete.',
        description: 'Nothing changed. Your work and unsaved drafts are still in this browser. Try again.',
      }
    case 'signed_in': {
      const description = claimDescription(outcome.claim)
      if (description === null) return null
      let title = 'Signed in.'
      if (outcome.email) title = `Signed in as ${outcome.email}.`
      return {variant: 'success', title, description}
    }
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
