import {useState} from 'react'
import {ActionList, ActionMenu, Button, IconButton, SegmentedControl} from '@primer/react'
import {KebabHorizontalIcon} from '@primer/octicons-react'
import {useTheme} from '../../AppTheme'
import {THEME_CHOICES, type ThemeChoice} from '../../theme'
import {AccountMark} from '../../components/account/AccountMark'
import {SignInDialog} from '../../components/account/SignInDialog'
import {SignOutDialog} from '../../components/account/SignOutDialog'
import {useIdentity} from '../../identity/IdentityProvider'
import {accountLabel} from '../../identity/types'
import {SettingGroup, SettingRow} from './SettingRow'
import {SignInGroup} from './SignInGroup'

const CHOICE_LABELS: Record<ThemeChoice, string> = {system: 'System', light: 'Light', dark: 'Midnight'}

/** System, Light or Midnight for this browser. The choice stays here and never reaches the server. */
function Appearance() {
  const {choice, choose} = useTheme()
  return (
    <SettingGroup title="Appearance">
      <SettingRow label="Theme" status="Saved in this browser.">
        <SegmentedControl aria-label="Theme" size="small">
          {THEME_CHOICES.map((option) => (
            <SegmentedControl.Button key={option} selected={choice === option} onClick={() => choose(option)}>
              {CHOICE_LABELS[option]}
            </SegmentedControl.Button>
          ))}
        </SegmentedControl>
      </SettingRow>
    </SettingGroup>
  )
}

function GuestAccount() {
  const {me} = useIdentity()
  const [signingIn, setSigningIn] = useState(false)
  let status = 'Sign-in is not available on this server, so your work stays with this browser.'
  if (me.sign_in_available) status = 'Your work stays with this browser until you sign in.'
  return (
    <>
      <SettingGroup title="Profile">
        <SettingRow label="A guest in this browser." status={status} leading={<AccountMark pictureUrl={null} size={40} />}>
          {me.sign_in_available && <Button variant="primary" onClick={() => setSigningIn(true)}>Sign in</Button>}
        </SettingRow>
        {signingIn && <SignInDialog onClose={() => setSigningIn(false)} />}
      </SettingGroup>
      <Appearance />
    </>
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
        <SettingRow label={name} status={label} leading={<AccountMark pictureUrl={me.account.picture_url} size={40} />}>
          <Button onClick={() => setSigningOut('here')}>Sign out</Button>
          <ActionMenu>
            <ActionMenu.Anchor>
              <IconButton icon={KebabHorizontalIcon} aria-label="More sign-out options" />
            </ActionMenu.Anchor>
            <ActionMenu.Overlay align="end">
              <ActionList>
                <ActionList.Item onSelect={() => setSigningOut('everywhere')}>Sign out everywhere…</ActionList.Item>
              </ActionList>
            </ActionMenu.Overlay>
          </ActionMenu>
        </SettingRow>
      </SettingGroup>
      <SignInGroup account={me.account} />
      <Appearance />
      {signingOut && <SignOutDialog everywhere={signingOut === 'everywhere'} onClose={() => setSigningOut(null)} />}
    </>
  )
}
