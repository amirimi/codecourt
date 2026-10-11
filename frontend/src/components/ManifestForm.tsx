import {useState, type FormEvent} from 'react'
import {Button, FormControl, Label, Stack, Text, Textarea} from '@primer/react'
import {ArrowRightIcon, XIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {requestJson} from '../api'
import type {ManifestResult} from '../types'

interface Props {
  context: 'prompt' | 'settings'
  submitLabel: string
  onSaved?: (result: ManifestResult) => void
  onDismissed?: () => void
}

export function ManifestForm({context, submitLabel, onSaved, onDismissed}: Props) {
  const navigate = useNavigate()
  const [manifest, setManifest] = useState('')
  const [result, setResult] = useState<ManifestResult | null>(null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setStatus('Reading direct dependencies…')
    try {
      const next = await requestJson<ManifestResult>('/api/manifest', {
        method: 'POST',
        body: JSON.stringify({manifest}),
      })
      setResult(next)
      setManifest('')
      setStatus('')
      onSaved?.(next)
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'The manifest could not be read.')
    } finally {
      setBusy(false)
    }
  }

  async function dismiss() {
    setBusy(true)
    setStatus('Saving this choice…')
    try {
      await requestJson('/api/manifest/dismiss', {method: 'POST'})
      onDismissed?.()
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'This choice could not be saved.')
    }
  }

  const dependencies = result?.dependency_count ?? 0
  const matches = result?.matched_package_count ?? 0

  return (
    <section className={context === 'prompt' ? 'manifest-prompt' : undefined}>
      <Stack gap="normal">
      {context === 'prompt' && (
        <Stack gap="condensed">
          <p className="eyebrow">Your stack</p>
          <h2 className="display display-large">Review changes closer to home.</h2>
          <p className="lede measure">
            These items come from every project in the archive. Paste a go.mod or requirements.txt and we'll
            pull from libraries you actually import.
          </p>
        </Stack>
      )}

      {!result ? (
        <Stack as="form" gap="normal" onSubmit={submit}>
          <FormControl>
            <FormControl.Label visuallyHidden>Dependency manifest</FormControl.Label>
            <Textarea
              rows={7}
              block
              autoSize
              minHeight={152}
              maxHeight={360}
              maxLength={100_000}
              resize="vertical"
              value={manifest}
              placeholder={'require (\n    google.golang.org/grpc v1.75.0\n)\n\n—or—\n\nDjango==5.2'}
              onChange={(event) => setManifest(event.target.value)}
            />
          </FormControl>
          <Stack direction="horizontal" gap="condensed" wrap="wrap">
            <Button type="submit" variant="primary" loading={busy} disabled={!manifest.trim()}>
              {submitLabel}
            </Button>
            {context === 'prompt' && (
              <Button type="button" variant="invisible" leadingVisual={XIcon} disabled={busy} onClick={() => void dismiss()}>
                Never ask again
              </Button>
            )}
          </Stack>
        </Stack>
      ) : (
        <Stack gap="normal" role="status">
          <p className="display display-medium">
            {matches} of your {dependencies} direct {dependencies === 1 ? 'dependency has' : 'dependencies have'} items here.
          </p>
          <Stack direction="horizontal" gap="condensed" wrap="wrap">
            {result.matched_packages.length
              ? result.matched_packages.map((name) => <Label key={name}>{name}</Label>)
              : <Text className="body-muted">No package matches yet.</Text>}
          </Stack>
          <Stack direction="horizontal">
            <Button trailingVisual={ArrowRightIcon} onClick={() => navigate(result.run_url)}>
              Start a run from your stack
            </Button>
          </Stack>
        </Stack>
      )}
        <Text size="small" className="body-muted">Only dependency names are kept, never the manifest itself.</Text>
        <p className="form-status" role="status">{status}</p>
      </Stack>
    </section>
  )
}
