import {useState} from 'react'
import {Button, FormControl, Label, PageLayout, Stack, Text, TextInput} from '@primer/react'
import {DownloadIcon, PlayIcon, TrashIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {requestJson, useApi} from '../api'
import {SignInDialog} from '../components/account/SignInDialog'
import {SignOutDialog} from '../components/account/SignOutDialog'
import {Failure, Loading} from '../components/AsyncState'
import {ManifestForm} from '../components/ManifestForm'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {useIdentity} from '../identity/IdentityProvider'
import {accountLabel, type GitHubConnection} from '../identity/types'
import type {SettingsResponse} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

const DELETE_CONFIRMATION = 'delete my activity'

function Identity() {
  const {me} = useIdentity()
  const [signingIn, setSigningIn] = useState(false)
  const [signingOut, setSigningOut] = useState<'here' | 'everywhere' | null>(null)
  if (me.account === null) {
    return (
      <Stack as="section" gap="condensed" aria-labelledby="identity-heading">
        <p className="eyebrow" id="identity-heading">IDENTITY</p>
        <h2 className="display display-large">A guest in this browser.</h2>
        <ul className="limits">
          <li>A cookie ties your work to this browser. Clearing it, or using another browser, starts a new guest.</li>
          <li>Signing in keeps your work in an account you can open on any device.</li>
        </ul>
        {me.sign_in_available ? (
          <Stack direction="horizontal" gap="condensed">
            <Button variant="primary" onClick={() => setSigningIn(true)}>
              {me.github_available ? 'Sign in with Google or GitHub' : 'Sign in with Google'}
            </Button>
          </Stack>
        ) : (
          <Text className="body-muted">Sign-in is not available on this server, so work stays with this browser.</Text>
        )}
        {signingIn && <SignInDialog onClose={() => setSigningIn(false)} />}
      </Stack>
    )
  }
  return (
    <Stack as="section" gap="condensed" aria-labelledby="identity-heading">
      <p className="eyebrow" id="identity-heading">IDENTITY</p>
      <h2 className="display display-large">Signed in as {accountLabel(me.account)}.</h2>
      <ul className="limits">
        <li>Your work belongs to your account and appears in every browser where you sign in.</li>
        <li>LiCode keeps your name, your email and the address of your profile photo from your latest sign-in.</li>
        <li>Your photo loads from its provider, so that provider can see when a LiCode page shows it. It never learns which page.</li>
      </ul>
      <Stack direction="horizontal" gap="condensed" wrap="wrap">
        <Button onClick={() => setSigningOut('here')}>Sign out</Button>
        <Button variant="invisible" onClick={() => setSigningOut('everywhere')}>Sign out on every device</Button>
      </Stack>
      {signingOut && <SignOutDialog everywhere={signingOut === 'everywhere'} onClose={() => setSigningOut(null)} />}
    </Stack>
  )
}

function fetchedOn(fetchedAt: string) {
  return new Date(fetchedAt).toLocaleDateString(undefined, {year: 'numeric', month: 'long', day: 'numeric'})
}

function GitHubSnapshotLine({github}: {github: GitHubConnection}) {
  if (github.fetched_at === null) return <li>GitHub didn't return your repositories at your last sign-in, so none are kept yet.</li>
  let languages = 'none of them name a language'
  if (github.languages.length > 0) languages = `mostly ${github.languages.join(', ')}`
  return (
    <li>
      Read on {fetchedOn(github.fetched_at)}. LiCode keeps {github.repositories} of your {github.public_repos} public
      repositories, leaving out forks and archives, and {languages}.
    </li>
  )
}

function GitHubSection() {
  const {me, connectGitHub, disconnectGitHub} = useIdentity()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  if (me.account === null || !me.github_available) return null
  const github = me.account.github
  const onlyGitHub = !me.account.providers.includes('google')

  async function run(action: () => Promise<void>, opening: string) {
    setBusy(true)
    setStatus(opening)
    try {
      await action()
      setStatus('')
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'GitHub could not be reached.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Stack as="section" gap="condensed" aria-labelledby="github-heading">
      <p className="eyebrow" id="github-heading">GITHUB</p>
      {github === null ? (
        <h2 className="display display-large">GitHub is not connected.</h2>
      ) : (
        <h2 className="display display-large">Connected as @{github.login}.</h2>
      )}
      <ul className="limits">
        <li>
          LiCode reads your public profile and the 100 public repositories you pushed to most recently. For each it keeps the
          name, primary language, topics, stars and last push.
        </li>
        <li>It asks GitHub for no access, so it never sees private code, and it keeps no GitHub token.</li>
        {github !== null && <GitHubSnapshotLine github={github} />}
        {github !== null && onlyGitHub && <li>GitHub is how you sign in, so it stays connected. Deleting your account removes it.</li>}
      </ul>
      <Stack direction="horizontal" gap="condensed" wrap="wrap">
        {github === null ? (
          <Button onClick={() => void run(connectGitHub, 'Opening GitHub…')} disabled={busy}>Connect GitHub</Button>
        ) : (
          <Button onClick={() => void run(connectGitHub, 'Opening GitHub…')} disabled={busy}>Refresh from GitHub</Button>
        )}
        {github !== null && !onlyGitHub && (
          <Button variant="invisible" onClick={() => void run(disconnectGitHub, 'Disconnecting…')} disabled={busy}>
            Disconnect GitHub
          </Button>
        )}
      </Stack>
      <p className="form-status" role="status">{status}</p>
    </Stack>
  )
}

function Deletion() {
  const {me, deleteActivity} = useIdentity()
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const [status, setStatus] = useState('')
  let label = 'Delete my activity'
  let consequence = 'This deletes every practice call, carry, investigation and kept check saved for this browser.'
  if (me.account !== null) {
    label = 'Delete my account and activity'
    consequence = 'This deletes your account and everything saved in it, and signs out every device.'
  }

  async function confirm() {
    setStatus('Deleting…')
    try {
      await deleteActivity(typed)
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'Nothing was deleted.')
    }
  }

  if (!open) {
    return (
      <Stack direction="horizontal" gap="condensed">
        <Button variant="danger" leadingVisual={TrashIcon} onClick={() => setOpen(true)}>{label}</Button>
      </Stack>
    )
  }
  return (
    <Stack gap="condensed" className="danger-zone" role="group" aria-label={label}>
      <Text>
        {consequence} Your practice calls leave the response counts others see. Unsaved drafts in this browser are deleted
        too. This cannot be undone.
      </Text>
      <FormControl>
        <FormControl.Label>Type “{DELETE_CONFIRMATION}” to confirm</FormControl.Label>
        <TextInput value={typed} onChange={(event) => setTyped(event.target.value)} autoComplete="off" />
      </FormControl>
      <Stack direction="horizontal" gap="condensed" wrap="wrap">
        <Button variant="danger" disabled={typed !== DELETE_CONFIRMATION} onClick={() => void confirm()}>{label}</Button>
        <Button variant="invisible" onClick={() => setOpen(false)}>Cancel</Button>
      </Stack>
      <p className="form-status" role="status">{status}</p>
    </Stack>
  )
}

export function SettingsScreen() {
  const navigate = useNavigate()
  const [refreshKey, setRefreshKey] = useState(0)
  const [status, setStatus] = useState('')
  const {data, error, loading} = useApi<SettingsResponse>('/api/settings', refreshKey)
  useDocumentTitle(titled('Settings'))

  async function clearManifest() {
    setStatus('Clearing the parsed manifest…')
    try {
      await requestJson('/api/manifest', {method: 'DELETE'})
      setStatus('')
      setRefreshKey((value) => value + 1)
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'The manifest could not be cleared.')
    }
  }

  if (loading) return <Loading label="Opening settings" />
  if (error || !data) return <Failure error={error ?? new Error('Settings are unavailable.')} />
  const {stack, activity} = data

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">SETTINGS</p>
          <h1 className="display display-hero">Your account, your data and your stack.</h1>
          <p className="lede measure">
            Who LiCode knows you as, what it keeps for you, how to take it with you or delete it, and the manifest that
            narrows practice runs.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="spacious">
          <Identity />
          <GitHubSection />

          <hr className="rule" />

          <Stack as="section" gap="condensed" aria-labelledby="data-heading">
            <p className="eyebrow" id="data-heading">YOUR DATA</p>
            <h2 className="display display-large">
              {activity.practice_calls} practice {activity.practice_calls === 1 ? 'call' : 'calls'} ·{' '}
              {activity.investigations} {activity.investigations === 1 ? 'investigation' : 'investigations'} ·{' '}
              {activity.kept_checks} kept {activity.kept_checks === 1 ? 'check' : 'checks'}
            </h2>
            <ul className="limits">
              <li>
                The export holds every practice call and reason, carry, your stack, and each investigation with its full
                event log and kept records.
              </li>
              <li>Unsaved edits stay in this browser's local storage until you save or discard them. They are not exported and never run.</li>
              <li>Practice calls feed the aggregate response counts shown to everyone. Investigations are never shared.</li>
              <li>
                LiCode counts visits with Umami, a cookieless tool running on LiCode's own server. It sees which pages
                load and a few steps such as sharing, never who you are or what you answered.
              </li>
            </ul>
            <Stack direction="horizontal" gap="condensed" wrap="wrap">
              <Button as="a" href="/api/account/export" download leadingVisual={DownloadIcon}>Download my activity</Button>
              <InternalLink to="/history">Open your history →</InternalLink>
            </Stack>
            <Deletion />
          </Stack>

          <hr className="rule" />

          <p className="eyebrow">YOUR STACK · PRACTICE ONLY</p>
          {stack.configured ? (
            <Stack as="section" gap="normal">
              <Stack direction="horizontal" justify="space-between" align="start" gap="normal">
                <Stack gap="none">
                  <p className="eyebrow">CURRENT MANIFEST</p>
                  <h2 className="display display-large">
                    {stack.dependency_count} direct {stack.dependency_count === 1 ? 'dependency' : 'dependencies'}
                  </h2>
                </Stack>
                <Label>{stack.item_count} {stack.item_count === 1 ? 'item' : 'items'}</Label>
              </Stack>
              <Text>
                {stack.matched_package_count} {stack.matched_package_count === 1 ? 'package has' : 'packages have'} matching changes in the archive.
              </Text>
              <Stack direction="horizontal" gap="condensed" wrap="wrap">
                {stack.matched_packages.length
                  ? stack.matched_packages.map((name) => <Label key={name}>{name}</Label>)
                  : <Text className="body-muted">No package matches yet.</Text>}
              </Stack>
              <details>
                <summary>View parsed manifest</summary>
                <ul>{stack.dependencies.map((name) => <li key={name}><code>{name}</code></li>)}</ul>
              </details>
              <Stack direction="horizontal" gap="condensed" wrap="wrap">
                <Button leadingVisual={PlayIcon} onClick={() => navigate(stack.run_url)}>Start a run from your stack</Button>
                <Button leadingVisual={TrashIcon} onClick={() => void clearManifest()}>Clear manifest</Button>
              </Stack>
            </Stack>
          ) : (
            <Stack gap="condensed">
              <h2 className="display display-large">No manifest saved.</h2>
              <Text className="body-muted">Add one below to make Your stack available in the archive.</Text>
            </Stack>
          )}

          <hr className="rule" />

          <div className="figure-pair">
            <Stack gap="condensed">
              <p className="eyebrow">{stack.configured ? 'REPLACE MANIFEST' : 'ADD A MANIFEST'}</p>
              <h2 className="display display-medium">
                {stack.configured ? 'Paste a new file to replace this stack.' : 'Paste the dependencies already in your build.'}
              </h2>
              <Text className="body-muted">Only normalized dependency names are kept, never the manifest itself.</Text>
            </Stack>
            <ManifestForm
              context="settings"
              submitLabel={stack.configured ? 'Replace this stack' : 'Save this stack'}
              onSaved={() => setRefreshKey((value) => value + 1)}
            />
          </div>
          <p className="form-status" role="status">{status}</p>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
