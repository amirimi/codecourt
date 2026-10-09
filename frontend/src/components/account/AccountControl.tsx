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

  const label = accountLabel(me.account)
  const pictureUrl = me.account.picture_url
  return (
    <>
      <ActionMenu>
        <ActionMenu.Button
          size="small"
          leadingVisual={() => <AccountMark pictureUrl={pictureUrl} />}
          className="chrome-account"
          aria-label={`Account: ${label}`}
        >
          <span className="chrome-account-label">{label}</span>
        </ActionMenu.Button>
        <ActionMenu.Overlay align="end">
          <ActionList>
            <ActionList.Item onSelect={() => navigate('/settings')}>Account and data</ActionList.Item>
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
