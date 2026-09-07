import {useState} from 'react'
import {Button, Label} from '@primer/react'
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
    <main className="publication-page settings-page">
      <header className="publication-heading">
        <div><p className="eyebrow">SETTINGS</p><h1>Your stack.</h1></div>
        <p>Use a parsed dependency manifest to draw archive runs from projects already present in your build.</p>
      </header>

      {stack.configured ? (
        <section className="current-manifest">
          <header><div><p className="eyebrow">CURRENT MANIFEST</p><h2>{stack.dependency_count} direct {stack.dependency_count === 1 ? 'dependency' : 'dependencies'}</h2></div><Label>{stack.item_count} {stack.item_count === 1 ? 'item' : 'items'}</Label></header>
          <p>{stack.matched_package_count} {stack.matched_package_count === 1 ? 'package has' : 'packages have'} matching changes in the archive.</p>
          <div className="package-list">
            {stack.matched_packages.length ? stack.matched_packages.map((name) => <Label key={name}>{name}</Label>) : <span>No package matches yet.</span>}
          </div>
          <details>
            <summary>View parsed manifest</summary>
            <ul>{stack.dependencies.map((name) => <li key={name}><code>{name}</code></li>)}</ul>
          </details>
          <div className="current-manifest-actions">
            <Button leadingVisual={PlayIcon} onClick={() => navigate(stack.run_url)}>Start a run from your stack</Button>
            <Button leadingVisual={TrashIcon} onClick={() => void clearManifest()}>Clear manifest</Button>
          </div>
        </section>
      ) : (
        <section className="plain-empty-state"><h2>No manifest for this browser.</h2><p>Add one below to make Your stack available in the archive.</p></section>
      )}

      <section className="manifest-editor">
        <div>
          <p className="eyebrow">{stack.configured ? 'REPLACE MANIFEST' : 'ADD A MANIFEST'}</p>
          <h2>{stack.configured ? 'Paste a new file to replace this stack.' : 'Paste the dependencies already in your build.'}</h2>
          <p>Only normalized dependency names stay with this anonymous browser session.</p>
        </div>
        <ManifestForm
          context="settings"
          submitLabel={stack.configured ? 'Replace this stack' : 'Save this stack'}
          onSaved={() => setRefreshKey((value) => value + 1)}
        />
      </section>
      <p className="form-status" role="status">{status}</p>
    </main>
  )
}
