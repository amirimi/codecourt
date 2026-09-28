import {useState} from 'react'
import {Button, Label, PageLayout, Stack, Text} from '@primer/react'
import {PlayIcon, TrashIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {ManifestForm} from '../components/ManifestForm'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import type {SettingsResponse} from '../types'

export function SettingsScreen() {
  const navigate = useNavigate()
  const [refreshKey, setRefreshKey] = useState(0)
  const [status, setStatus] = useState('')
  const {data, error, loading} = useApi<SettingsResponse>('/api/settings', refreshKey)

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
  const {stack, session} = data

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">SETTINGS</p>
          <h1 className="display display-hero">This browser and your stack.</h1>
          <p className="lede measure">
            What LiCode keeps for this browser, what you can take with you, and the manifest that narrows practice runs.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="spacious">
          <Stack as="section" gap="condensed" aria-labelledby="session-heading">
            <p className="eyebrow" id="session-heading">THIS BROWSER</p>
            <h2 className="display display-large">
              {session.practice_calls} practice {session.practice_calls === 1 ? 'call' : 'calls'} ·{' '}
              {session.investigations} {session.investigations === 1 ? 'investigation' : 'investigations'} ·{' '}
              {session.kept_checks} kept {session.kept_checks === 1 ? 'check' : 'checks'}
            </h2>
            <ul className="limits">
              <li>There is no account. An anonymous cookie ties this work to this browser, and clearing it loses access.</li>
              <li>
                Each kept check exports as a JSON record and a runnable Python file from its page. There is no bulk export of
                all activity yet.
              </li>
              <li>Unsaved edits stay in this browser's local storage until you save or discard them, and they never run.</li>
              <li>Practice calls feed the aggregate response counts shown to everyone. Investigations are never shared.</li>
            </ul>
            <InternalLink to="/history">Open your history →</InternalLink>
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
              <h2 className="display display-large">No manifest for this browser.</h2>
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
              <Text className="body-muted">Only normalized dependency names stay with this anonymous browser session.</Text>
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
