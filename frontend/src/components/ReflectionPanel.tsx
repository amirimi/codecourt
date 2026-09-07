import {useState, type FormEvent} from 'react'
import {Button, FormControl, SegmentedControl, Stack, Text, Textarea} from '@primer/react'
import {KeybindingHint} from '@primer/react/experimental'
import {requestJson} from '../api'

const confidenceLabels = ['Low', 'Medium', 'High']

interface Props {
  judgmentId: string
  decisionLabel: string
  search: string
  confidence: number | null
  onConfidenceChange: (value: number | null) => void
  onSaved: (revealUrl: string) => void
}

export function ReflectionPanel({judgmentId, decisionLabel, search, confidence, onConfidenceChange, onSaved}: Props) {
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')

  async function save(skip: boolean) {
    if (busy) return
    setBusy(true)
    setStatus(skip ? 'Opening the outcome…' : 'Saving your note…')
    try {
      const response = await requestJson<{reveal_url: string}>(
        `/api/judgments/${judgmentId}/reflection${search}`,
        {
          method: 'POST',
          body: JSON.stringify({reason: skip ? null : reason || null, confidence: skip ? null : confidence}),
        },
      )
      onSaved(response.reveal_url)
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'The reflection could not be saved.')
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void save(false)
  }

  return (
    <div className="rail-panel">
      <Stack as="form" gap="condensed" onSubmit={onSubmit}>
        <h2 className="rail-heading">Judgment locked</h2>
        <Text size="small">
          <strong>{decisionLabel}</strong> · cannot be changed
        </Text>
        <FormControl>
          <FormControl.Label>What drove your call?</FormControl.Label>
          <FormControl.Caption>Optional</FormControl.Caption>
          <Textarea
            block
            rows={3}
            maxLength={600}
            resize="vertical"
            value={reason}
            placeholder="One sentence: what made you pause—or proceed?"
            onChange={(event) => setReason(event.target.value)}
          />
        </FormControl>
        <SegmentedControl aria-label="Confidence" size="small" fullWidth>
          {confidenceLabels.map((label, index) => (
            <SegmentedControl.Button
              key={label}
              selected={confidence === index + 1}
              onClick={() => onConfidenceChange(index + 1)}
            >
              {label}
            </SegmentedControl.Button>
          ))}
        </SegmentedControl>
        <Stack direction="horizontal" gap="condensed" wrap="wrap">
          <Button type="submit" variant="primary" loading={busy}>See the outcome</Button>
          <Button type="button" variant="invisible" disabled={busy} onClick={() => void save(true)}>
            Skip both <KeybindingHint keys="Escape" />
          </Button>
        </Stack>
        <p className="form-status" role="status">{status}</p>
      </Stack>
    </div>
  )
}
