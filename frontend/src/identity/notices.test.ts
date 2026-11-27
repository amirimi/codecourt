import {describe, expect, it} from 'vitest'
import {noticeForOutcome} from './notices'
import {accountLabel, type Account} from './types'

describe('sign-in outcomes are told plainly', () => {
  it('stays quiet after a sign-in, since the avatar already shows it', () => {
    expect(noticeForOutcome({status: 'signed_in', email: 'alice@example.test'})).toBeNull()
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
