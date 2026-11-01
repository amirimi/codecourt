import {describe, expect, it} from 'vitest'
import {describeHoldings, describeWork, noticeForOutcome} from './notices'
import {accountLabel, type Account, type ClaimMode, type Work} from './types'

describe('sign-in outcomes are told plainly', () => {
  it('names only the kinds of work that exist', () => {
    expect(describeWork({practice_calls: 2, investigations: 0, kept_checks: 1})).toBe('2 practice calls and 1 kept check')
    expect(describeWork({practice_calls: 0, investigations: 1, kept_checks: 0})).toBe('1 investigation')
  })

  it('counts drafts kept only in this browser alongside saved work', () => {
    expect(describeHoldings({practice_calls: 1, investigations: 1, kept_checks: 0}, 2)).toBe(
      '1 practice call, 1 investigation and 2 unsaved drafts',
    )
    expect(describeHoldings({practice_calls: 0, investigations: 0, kept_checks: 0}, 1)).toBe('1 unsaved draft')
    expect(describeHoldings(null, 0)).toBe('')
  })

  it('says what moved and what overlapped after a merge', () => {
    const notice = noticeForOutcome({
      status: 'signed_in',
      email: 'alice@example.test',
      claim: {
        mode: 'merged',
        moved: {practice_calls: 1, investigations: 1, kept_checks: 0},
        dropped_practice_calls: 1,
        dropped_carries: 0,
        guest_owner_ref: 'guest',
      },
    })
    expect(notice?.title).toBe('Signed in as alice@example.test.')
    expect(notice?.description).toContain('1 practice call and 1 investigation')
    expect(notice?.description).toContain("your account's versions were kept")
  })

  it('says guest work that would pass the account limit stayed in this browser', () => {
    const notice = noticeForOutcome({
      status: 'signed_in',
      email: 'alice@example.test',
      claim: {mode: 'over_limit', moved: null, dropped_practice_calls: 0, dropped_carries: 0, guest_owner_ref: null},
    })
    expect(notice?.description).toBe(
      'Your account holds close to the most work LiCode keeps per person, so the work in this browser was not added. It stays here as a guest and comes back when you sign out.',
    )
  })

  it('stays quiet when a sign-in moved, dropped and refused nothing, since the avatar already shows it', () => {
    const signedIn = (mode: ClaimMode, moved: Work | null = null) =>
      noticeForOutcome({
        status: 'signed_in',
        email: 'alice@example.test',
        claim: {mode, moved, dropped_practice_calls: 0, dropped_carries: 0, guest_owner_ref: null},
      })
    for (const mode of ['none', 'declined', 'already_claimed', 'attached', 'merged'] as ClaimMode[]) {
      expect(signedIn(mode)).toBeNull()
    }
    expect(signedIn('merged', {practice_calls: 0, investigations: 0, kept_checks: 0})).toBeNull()
    expect(signedIn('attached', {practice_calls: 1, investigations: 0, kept_checks: 0})?.description).toContain('1 practice call')
    expect(signedIn('claimed_elsewhere')?.description).toContain('another account')
    expect(signedIn('over_limit')?.variant).toBe('success')
  })

  it('reassures that a cancelled or failed sign-in changed nothing', () => {
    expect(noticeForOutcome({status: 'cancelled'})?.description).toContain('Nothing changed')
    expect(noticeForOutcome({status: 'failed'})?.variant).toBe('critical')
    expect(noticeForOutcome({status: 'none'})).toBeNull()
  })
})

describe('GitHub connections are told plainly', () => {
  it('names the connected login, and why a connection was refused', () => {
    expect(noticeForOutcome({status: 'connected', login: 'octo'})?.title).toBe('GitHub connected as @octo.')
    expect(noticeForOutcome({status: 'connect_refused', reason: 'taken'})?.description).toContain('someone else')
    expect(noticeForOutcome({status: 'connect_refused', reason: 'other_connected'})?.description).toContain('Disconnect it')
  })

  it('names an account by email, else its GitHub login, else its name', () => {
    const account: Account = {email: null, name: 'Octo Cat', picture_url: null, providers: ['github'], github: null, onboarded: true}
    expect(accountLabel({...account, email: 'o@example.test'})).toBe('o@example.test')
    const github = {login: 'octo', fetched_at: null, public_repos: null, repositories: 0, languages: []}
    expect(accountLabel({...account, github})).toBe('@octo')
    expect(accountLabel(account)).toBe('Octo Cat')
  })
})
