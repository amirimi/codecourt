import {useEffect, useState, type FormEvent} from 'react'
import {Button, FormControl, PageLayout, Radio, RadioGroup, Stack, Textarea} from '@primer/react'
import {KeybindingHint} from '@primer/react/experimental'
import {useLocation, useNavigate, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {ScopeNote} from '../components/ScopeNote'
import type {ReflectionResponse} from '../types'

const confidenceLabels = ['Low', 'Medium', 'High']

export function ReflectionScreen() {
  const {slug = ''} = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const {data, error, loading} = useApi<ReflectionResponse>(`/api/items/${slug}/reflection${location.search}`)
  const [reason, setReason] = useState('')
  const [confidence, setConfidence] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [status, setStatus] = useState('')

  useEffect(() => {
    if (!(error instanceof ApiError) || error.status !== 409) return
    const detail = (error.payload as {detail?: {item_url?: string}}).detail
    if (detail?.item_url) navigate(detail.item_url, {replace: true})
  }, [error, navigate])

  async function continueToReveal(skip = false) {
    if (!data || submitting) return
    setSubmitting(true)
    setStatus(skip ? 'Opening the reveal…' : 'Saving your note…')
    try {
      const response = await requestJson<{reveal_url: string}>(
        `/api/judgments/${data.judgment.id}/reflection${location.search}`,
        {
          method: 'POST',
          body: JSON.stringify({reason: skip ? null : reason || null, confidence: skip ? null : confidence}),
        },
      )
      navigate(response.reveal_url)
    } catch (caught) {
      setSubmitting(false)
      setStatus(caught instanceof Error ? caught.message : 'The reflection could not be saved.')
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void continueToReveal()
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey) return
      if (event.key === 'Escape') {
        event.preventDefault()
        void continueToReveal(true)
        return
      }
      if (event.target === document.body && ['1', '2', '3'].includes(event.key)) {
        event.preventDefault()
        setConfidence(Number(event.key))
      }
      if (event.target === document.body && event.key === 'Enter') {
        event.preventDefault()
        void continueToReveal()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Locking your call" />
  if (error || !data) return <Failure error={error ?? new Error('This reflection is unavailable.')} />

  return (
    <PageLayout containerWidth="medium" padding="none" rowGap="normal" className="register-publication register-voice">
      <PageLayout.Content>
        <Stack gap="spacious">
          <Stack gap="condensed">
            <ScopeNote scope={data.scope} />
            <p className="eyebrow">JUDGMENT LOCKED</p>
            <Stack direction="horizontal" align="baseline" gap="condensed">
              <span className="display display-small">{data.judgment.decision_label}</span>
              <span className="meta-row">cannot be changed</span>
            </Stack>
            <h1 className="display display-hero">What drove your call?</h1>
            <p className="lede measure">Capture the thought now, before the outcome changes how the diff looks.</p>
          </Stack>

          <Stack as="form" gap="spacious" onSubmit={onSubmit}>
            <FormControl>
              <FormControl.Label>Why?</FormControl.Label>
              <FormControl.Caption>Optional</FormControl.Caption>
              <Textarea
                block
                value={reason}
                rows={4}
                maxLength={600}
                resize="vertical"
                placeholder="One sentence: what made you pause—or proceed?"
                onChange={(event) => setReason(event.target.value)}
              />
            </FormControl>

            <RadioGroup name="confidence" onChange={(value) => setConfidence(value ? Number(value) : null)}>
              <RadioGroup.Label>Confidence</RadioGroup.Label>
              <RadioGroup.Caption>Optional</RadioGroup.Caption>
              <Stack direction="horizontal" gap="normal">
                {confidenceLabels.map((label, index) => {
                  const value = String(index + 1)
                  return (
                    <FormControl key={value}>
                      <Radio value={value} checked={confidence === index + 1} />
                      <FormControl.Label><KeybindingHint keys={value} /> {label}</FormControl.Label>
                    </FormControl>
                  )
                })}
              </Stack>
            </RadioGroup>

            <Stack direction="horizontal" gap="condensed" wrap="wrap">
              <Button type="submit" variant="primary" size="large" loading={submitting}>
                Continue to reveal
              </Button>
              <Button type="button" size="large" disabled={submitting} onClick={() => void continueToReveal(true)}>
                Skip both <KeybindingHint keys="Escape" />
              </Button>
            </Stack>
            <p className="form-status" role="status">{status}</p>
          </Stack>
        </Stack>
      </PageLayout.Content>
    </PageLayout>
  )
}
