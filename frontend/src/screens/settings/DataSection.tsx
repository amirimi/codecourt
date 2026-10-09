import {useState} from 'react'
import {Button, Dialog, FormControl, TextInput} from '@primer/react'
import {DownloadIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../../api'
import {Failure, Loading} from '../../components/AsyncState'
import {useIdentity} from '../../identity/IdentityProvider'
import {describeWork} from '../../identity/notices'
import {hasWork} from '../../identity/types'
import type {SettingsResponse} from '../../types'
import {SettingGroup, SettingRow} from './SettingRow'

const DELETE_CONFIRMATION = 'delete my activity'

function DeleteDialog({label, onClose}: {label: string; onClose: () => void}) {
  const {me, deleteActivity} = useIdentity()
  const [typed, setTyped] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  let consequence = 'This deletes every practice call, carry, investigation and kept check saved for this browser.'
  if (me.account !== null) consequence = 'This deletes your account and everything saved in it, and signs out every device.'

  async function confirm() {
    setBusy(true)
    setStatus('Deleting…')
    try {
      await deleteActivity(typed)
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'Nothing was deleted.')
    }
  }

  return (
    <Dialog
      title={`${label}?`}
      onClose={onClose}
      footerButtons={[
        {content: 'Cancel', onClick: onClose, disabled: busy},
        {content: label, buttonType: 'danger', onClick: () => void confirm(), disabled: busy || typed !== DELETE_CONFIRMATION},
      ]}
    >
      <p>
        {consequence} Your practice calls leave the response counts others see. Unsaved drafts in this browser are deleted
        too. This cannot be undone.
      </p>
      <FormControl>
        <FormControl.Label>Type “{DELETE_CONFIRMATION}” to confirm</FormControl.Label>
        <TextInput value={typed} onChange={(event) => setTyped(event.target.value)} autoComplete="off" block />
      </FormControl>
      <p className="form-status" role="status">{status}</p>
    </Dialog>
  )
}

export function DataSection() {
  const {me} = useIdentity()
  const navigate = useNavigate()
  const [deleting, setDeleting] = useState(false)
  const {data, error, loading} = useApi<SettingsResponse>('/api/settings')
  if (loading) return <Loading label="Opening your data" />
  if (error || !data) return <Failure error={error ?? new Error('Your data is unavailable.')} />
  let label = 'Delete my activity'
  let status = "Deletes everything saved for this browser."
  if (me.account !== null) {
    label = 'Delete my account and activity'
    status = 'Deletes your account and everything in it.'
  }
  let saved = 'Nothing saved yet.'
  if (hasWork(data.activity)) {
    const work = describeWork(data.activity)
    saved = `${work.charAt(0).toUpperCase()}${work.slice(1)} saved.`
  }

  return (
    <>
      <SettingGroup title="Your data">
        <SettingRow label="Export" status="Everything saved for you, as JSON.">
          <Button as="a" href="/api/account/export" download leadingVisual={DownloadIcon}>Download my activity</Button>
        </SettingRow>
        <SettingRow label="History" status={saved}>
          <Button onClick={() => navigate('/history')}>Open history</Button>
        </SettingRow>
      </SettingGroup>
      <details className="setting-disclosure">
        <summary>What is shared and what is counted</summary>
        <ul className="limits">
          <li>
            The export holds every practice call and reason, carry, your stack, and each investigation with its full event
            log and kept records.
          </li>
          <li>Unsaved edits stay in this browser's local storage until you save or discard them. They are not exported and never run.</li>
          <li>Practice calls feed the aggregate response counts shown to everyone. Investigations are never shared.</li>
          <li>
            LiCode counts visits with Umami, a cookieless tool running on LiCode's own server. It sees which pages load and a
            few steps such as sharing, never who you are or what you answered.
          </li>
        </ul>
      </details>
      <SettingGroup title="Danger zone" tone="danger">
        <SettingRow label={label} status={status}>
          <Button variant="danger" onClick={() => setDeleting(true)}>Delete…</Button>
        </SettingRow>
      </SettingGroup>
      {deleting && <DeleteDialog label={label} onClose={() => setDeleting(false)} />}
    </>
  )
}
