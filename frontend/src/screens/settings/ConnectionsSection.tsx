import {useState} from 'react'
import {ActionList, ActionMenu, Button, Dialog, IconButton, Label} from '@primer/react'
import {KebabHorizontalIcon, MarkGithubIcon} from '@primer/octicons-react'
import {SignInDialog} from '../../components/account/SignInDialog'
import {useIdentity} from '../../identity/IdentityProvider'
import type {Account, GitHubConnection} from '../../identity/types'
import {SettingGroup, SettingRow} from './SettingRow'

const SETTINGS_PATH = '/settings/connections'

function GoogleMark() {
  return (
    <span className="provider-mark" aria-hidden="true">
      G
    </span>
  )
}

function fetchedOn(fetchedAt: string) {
  return new Date(fetchedAt).toLocaleDateString(undefined, {year: 'numeric', month: 'long', day: 'numeric'})
}

function KeptDialog({github, onClose}: {github: GitHubConnection; onClose: () => void}) {
  return (
    <Dialog title="What LiCode kept from GitHub" onClose={onClose} footerButtons={[{content: 'Done', onClick: onClose}]}>
      {github.fetched_at === null ? (
        <p>GitHub didn't return your repositories at your last sign-in, so none are kept yet.</p>
      ) : (
        <div className="kept-summary">
          <p>
            Read on {fetchedOn(github.fetched_at)}. LiCode keeps {github.repositories} of your {github.public_repos} public
            repositories, leaving out forks and archives.
          </p>
          {github.languages.length > 0 && (
            <div className="kept-languages" aria-label="Most used languages">
              {github.languages.map((language) => (
                <Label key={language}>{language}</Label>
              ))}
            </div>
          )}
        </div>
      )}
      <ul className="limits">
        <li>
          LiCode reads your public profile and the 100 public repositories you pushed to most recently. For each it keeps the
          name, primary language, topics, stars and last push.
        </li>
        <li>It asks GitHub for no access, so it never sees private code, and it keeps no GitHub token.</li>
      </ul>
    </Dialog>
  )
}

function DisconnectDialog({login, onClose}: {login: string | null; onClose: () => void}) {
  const {disconnectGitHub} = useIdentity()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  async function confirm() {
    setBusy(true)
    setStatus('Disconnecting…')
    try {
      await disconnectGitHub()
      onClose()
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'GitHub was not disconnected.')
    }
  }

  return (
    <Dialog
      title="Disconnect GitHub?"
      onClose={onClose}
      footerButtons={[
        {content: 'Cancel', onClick: onClose, disabled: busy},
        {content: 'Disconnect', buttonType: 'danger', onClick: () => void confirm(), disabled: busy},
      ]}
    >
      <p>
        LiCode deletes @{login} and what it kept from GitHub. Google still signs you in, and you can connect GitHub again
        at any time.
      </p>
      <p className="form-status" role="status">{status}</p>
    </Dialog>
  )
}

function GitHubRow({account}: {account: Account}) {
  const {connectGitHub} = useIdentity()
  const [open, setOpen] = useState<'kept' | 'disconnect' | null>(null)
  const [status, setStatus] = useState('')
  const github = account.github
  const onlyGitHub = !account.providers.includes('google')

  async function go() {
    setStatus('Opening GitHub…')
    try {
      await connectGitHub(SETTINGS_PATH)
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'GitHub could not be reached.')
    }
  }

  if (github === null) {
    return (
      <SettingRow label="GitHub" status={status || 'Not connected.'} leading={<MarkGithubIcon size={20} />}>
        <Button onClick={() => void go()}>Connect</Button>
      </SettingRow>
    )
  }
  let line = `@${github.login}`
  if (onlyGitHub) line = `@${github.login} · your sign-in method`
  return (
    <SettingRow label="GitHub" status={status || line} leading={<MarkGithubIcon size={20} />}>
      <Button onClick={() => void go()}>Refresh</Button>
      <ActionMenu>
        <ActionMenu.Anchor>
          <IconButton icon={KebabHorizontalIcon} aria-label="More GitHub options" />
        </ActionMenu.Anchor>
        <ActionMenu.Overlay align="end">
          <ActionList>
            <ActionList.Item onSelect={() => setOpen('kept')}>What LiCode kept</ActionList.Item>
            {!onlyGitHub && (
              <ActionList.Item variant="danger" onSelect={() => setOpen('disconnect')}>
                Disconnect
              </ActionList.Item>
            )}
          </ActionList>
        </ActionMenu.Overlay>
      </ActionMenu>
      {open === 'kept' && <KeptDialog github={github} onClose={() => setOpen(null)} />}
      {open === 'disconnect' && <DisconnectDialog login={github.login} onClose={() => setOpen(null)} />}
    </SettingRow>
  )
}

function GuestConnections() {
  const {me} = useIdentity()
  const [signingIn, setSigningIn] = useState(false)
  return (
    <SettingGroup title="Sign-in providers">
      <SettingRow label="Google" status="Sign in to connect." leading={<GoogleMark />} />
      {me.github_available && <SettingRow label="GitHub" status="Sign in to connect." leading={<MarkGithubIcon size={20} />} />}
      {me.sign_in_available && (
        <SettingRow label="Sign in" status="Either provider keeps your work in one account.">
          <Button variant="primary" onClick={() => setSigningIn(true)}>Sign in</Button>
        </SettingRow>
      )}
      {signingIn && <SignInDialog onClose={() => setSigningIn(false)} />}
    </SettingGroup>
  )
}

export function ConnectionsSection() {
  const {me} = useIdentity()
  if (me.account === null) return <GuestConnections />
  const account = me.account
  let google = 'Not connected.'
  if (account.providers.includes('google')) google = account.email ?? 'Connected.'
  return (
    <SettingGroup title="Sign-in providers">
      <SettingRow label="Google" status={google} leading={<GoogleMark />} />
      {me.github_available && <GitHubRow account={account} />}
    </SettingGroup>
  )
}
