import {useState} from 'react'
import {Button, Label, PageLayout, Stack, Text} from '@primer/react'
import {PlayIcon, TrashIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {ManifestForm} from '../components/ManifestForm'
import type {StackState} from '../types'

interface SettingsResponse {
  stack: StackState
}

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
  const {stack} = data

  return (
    <PageLayout containerWidth="large" padding="none" rowGap="normal" className="register-publication">
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">SETTINGS</p>
          <h1 className="display display-hero">Your stack.</h1>
          <p className="lede measure">
            Use a parsed dependency manifest to draw archive runs from projects already present in your build.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="spacious">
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
    </PageLayout>
  )
}
