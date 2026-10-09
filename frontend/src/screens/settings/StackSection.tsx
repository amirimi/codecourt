import {useState} from 'react'
import {Button} from '@primer/react'
import {PlayIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {requestJson, useApi} from '../../api'
import {Failure, Loading} from '../../components/AsyncState'
import {ManifestForm} from '../../components/ManifestForm'
import type {SettingsResponse} from '../../types'
import {SettingGroup, SettingRow} from './SettingRow'

function plural(count: number, one: string, many: string) {
  if (count === 1) return `${count} ${one}`
  return `${count} ${many}`
}

export function StackSection() {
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

  if (loading) return <Loading label="Opening your stack" />
  if (error || !data) return <Failure error={error ?? new Error('Your stack is unavailable.')} />
  const {stack} = data

  return (
    <>
      <SettingGroup title="Your stack">
        {stack.configured ? (
          <SettingRow
            label="Current manifest"
            status={`${plural(stack.dependency_count, 'direct dependency', 'direct dependencies')} · ${plural(stack.item_count, 'matching item', 'matching items')}`}
          >
            <Button leadingVisual={PlayIcon} onClick={() => navigate(stack.run_url)}>Start a run</Button>
            <Button onClick={() => void clearManifest()}>Clear</Button>
          </SettingRow>
        ) : (
          <SettingRow label="No manifest saved" status="Practice runs use every case until you add one." />
        )}
      </SettingGroup>
      {stack.configured && (
        <details className="setting-disclosure">
          <summary>View parsed manifest</summary>
          <p className="setting-disclosure-note">
            {plural(stack.matched_package_count, 'package has', 'packages have')} matching changes in the archive
            {stack.matched_packages.length > 0 && `: ${stack.matched_packages.join(', ')}`}.
          </p>
          <ul>{stack.dependencies.map((name) => <li key={name}><code>{name}</code></li>)}</ul>
        </details>
      )}
      <section className="setting-group" aria-label={stack.configured ? 'Replace manifest' : 'Add a manifest'}>
        <h2 className="setting-group-title">{stack.configured ? 'Replace manifest' : 'Add a manifest'}</h2>
        <ManifestForm
          context="settings"
          submitLabel={stack.configured ? 'Replace this stack' : 'Save this stack'}
          onSaved={() => setRefreshKey((value) => value + 1)}
        />
      </section>
      <p className="form-status" role="status">{status}</p>
    </>
  )
}
