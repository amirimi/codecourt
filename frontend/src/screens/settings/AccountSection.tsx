import {useState} from 'react'
import {Button} from '@primer/react'
import {AccountMark} from '../../components/account/AccountMark'
import {SignInDialog} from '../../components/account/SignInDialog'
import {SignOutDialog} from '../../components/account/SignOutDialog'
import {useIdentity} from '../../identity/IdentityProvider'
import {accountLabel} from '../../identity/types'
import {SettingGroup, SettingRow} from './SettingRow'

function GuestAccount() {
  const {me} = useIdentity()
  const [signingIn, setSigningIn] = useState(false)
  let status = 'Sign-in is not available on this server, so your work stays with this browser.'
  if (me.sign_in_available) status = 'Your work stays with this browser until you sign in.'
  return (
    <SettingGroup title="Profile">
      <SettingRow label="A guest in this browser." status={status} leading={<AccountMark pictureUrl={null} size={40} />}>
        {me.sign_in_available && <Button variant="primary" onClick={() => setSigningIn(true)}>Sign in</Button>}
      </SettingRow>
      {signingIn && <SignInDialog onClose={() => setSigningIn(false)} />}
    </SettingGroup>
  )
}

export function AccountSection() {
  const {me} = useIdentity()
  const [signingOut, setSigningOut] = useState<'here' | 'everywhere' | null>(null)
  if (me.account === null) return <GuestAccount />
  const label = accountLabel(me.account)
  let name = me.account.name ?? label
  if (name === label) name = 'Your account'
  return (
    <>
      <SettingGroup title="Profile">
        <SettingRow label={name} status={label} leading={<AccountMark pictureUrl={me.account.picture_url} size={40} />} />
      </SettingGroup>
      <SettingGroup title="Sessions">
        <SettingRow label="This device" status="Signed in here.">
          <Button onClick={() => setSigningOut('here')}>Sign out</Button>
        </SettingRow>
        <SettingRow label="Every device" status="Ends the sign-in on every browser.">
          <Button onClick={() => setSigningOut('everywhere')}>Sign out everywhere…</Button>
        </SettingRow>
      </SettingGroup>
      {signingOut && <SignOutDialog everywhere={signingOut === 'everywhere'} onClose={() => setSigningOut(null)} />}
    </>
  )
}
