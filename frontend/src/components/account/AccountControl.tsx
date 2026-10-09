import {useState} from 'react'
import {ActionList, ActionMenu, Button} from '@primer/react'
import {useNavigate} from 'react-router-dom'
import {useIdentity} from '../../identity/IdentityProvider'
import {accountLabel} from '../../identity/types'
import {ShareDialog} from '../share/ShareDialog'
import {nativeShareAvailable, shareNatively} from '../share/ShareOptions'
import {sitePage} from '../share/shareLink'
import {AccountMark} from './AccountMark'
import {SignInDialog} from './SignInDialog'
import {SignOutDialog} from './SignOutDialog'

export function AccountControl() {
  const {me} = useIdentity()
  const navigate = useNavigate()
  const [signingIn, setSigningIn] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [sharing, setSharing] = useState(false)

  if (me.account === null) {
    if (!me.sign_in_available) return null
    return (
      <>
        <Button size="small" className="chrome-account" onClick={() => setSigningIn(true)}>
          Sign in
        </Button>
        {signingIn && <SignInDialog onClose={() => setSigningIn(false)} />}
      </>
    )
  }
  function shareSite() {
    if (nativeShareAvailable()) {
      void shareNatively(sitePage(), false)
      return
    }
    setSharing(true)
  }

  const account = me.account
  const label = accountLabel(account)
  let name = account.name
  if (name === label) name = null
  return (
    <>
      <ActionMenu>
        <ActionMenu.Button
          size="small"
          className="chrome-account chrome-account--photo"
          aria-label={`Account: ${label}`}
        >
          <AccountMark pictureUrl={account.picture_url} />
        </ActionMenu.Button>
        <ActionMenu.Overlay align="end" width="medium">
          <div className="account-menu-identity">
            <AccountMark pictureUrl={account.picture_url} size={36} />
            <div className="account-menu-names">
              {name && <span className="account-menu-name">{name}</span>}
              <span className="account-menu-label">{label}</span>
            </div>
          </div>
          <ActionList>
            <ActionList.Divider />
            <ActionList.Item onSelect={() => navigate('/settings')}>Settings</ActionList.Item>
            <ActionList.Item onSelect={() => navigate('/history')}>History</ActionList.Item>
            <ActionList.Item onSelect={() => shareSite()}>Share LiCode</ActionList.Item>
            <ActionList.Divider />
            <ActionList.Item onSelect={() => setSigningOut(true)}>Sign out</ActionList.Item>
          </ActionList>
        </ActionMenu.Overlay>
      </ActionMenu>
      {signingOut && <SignOutDialog everywhere={false} onClose={() => setSigningOut(false)} />}
      {sharing && <ShareDialog page={sitePage()} title="Share LiCode" onClose={() => setSharing(false)} />}
    </>
  )
}
