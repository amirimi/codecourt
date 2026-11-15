import {describe, expect, it} from 'vitest'
import {describeHoldings, describeWork, noticeForOutcome} from './notices'
import {accountLabel, type Account, type ClaimMode, type Work} from './types'

describe('sign-in outcomes are told plainly', () => {
  it('names only the kinds of work that exist', () => {
    expect(describeWork({calls: 3, investigations: 2, kept_checks: 1})).toBe('3 calls, 2 investigations and 1 kept check')
    expect(describeWork({calls: 0, investigations: 0, kept_checks: 1})).toBe('1 kept check')
  })

  it('counts drafts kept only in this browser alongside saved work', () => {
    expect(describeHoldings({calls: 0, investigations: 1, kept_checks: 1}, 2)).toBe('1 investigation, 1 kept check and 2 unsaved drafts')
    expect(describeHoldings({calls: 0, investigations: 0, kept_checks: 0}, 1)).toBe('1 unsaved draft')
    expect(describeHoldings(null, 0)).toBe('')
  })

  it('says what moved after a merge', () => {
    const notice = noticeForOutcome({
      status: 'signed_in',
      email: 'alice@example.test',
      claim: {mode: 'merged', moved: {calls: 0, investigations: 1, kept_checks: 2}, guest_owner_ref: 'guest'},
    })
    expect(notice?.title).toBe('Signed in as alice@example.test.')
    expect(notice?.description).toBe('Moved into your account from this browser: 1 investigation and 2 kept checks.')
  })

  it('says guest work that would pass the account limit stayed in this browser', () => {
    const notice = noticeForOutcome({
      status: 'signed_in',
      email: 'alice@example.test',
      claim: {mode: 'over_limit', moved: null, guest_owner_ref: null},
    })
    expect(notice?.description).toBe(
      'Your account holds close to the most work LiCode keeps per person, so the work in this browser was not added. It stays here as a guest and comes back when you sign out.',
    )
  })

  it('stays quiet when a sign-in moved and refused nothing, since the avatar already shows it', () => {
    const signedIn = (mode: ClaimMode, moved: Work | null = null) =>
      noticeForOutcome({
        status: 'signed_in',
        email: 'alice@example.test',
        claim: {mode, moved, guest_owner_ref: null},
      })
    for (const mode of ['none', 'declined', 'already_claimed', 'attached', 'merged'] as ClaimMode[]) {
      expect(signedIn(mode)).toBeNull()
    }
    expect(signedIn('merged', {calls: 0, investigations: 0, kept_checks: 0})).toBeNull()
    expect(signedIn('attached', {calls: 0, investigations: 1, kept_checks: 0})?.description).toContain('1 investigation')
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
