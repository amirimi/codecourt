import {useEffect, useState, type FormEvent} from 'react'
import {Button, FormControl, Radio, RadioGroup, Stack, Textarea} from '@primer/react'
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
    <main className="publication-page reflection-page">
      <ScopeNote scope={data.scope} />
      <header className="reflection-heading prose-measure">
        <p className="eyebrow">JUDGMENT LOCKED</p>
        <p className="locked-choice">{data.judgment.decision_label} <span>cannot be changed</span></p>
        <h1>What drove your call?</h1>
        <p>Capture the thought now, before the outcome changes how the diff looks.</p>
      </header>

      <form className="reflection-form" onSubmit={onSubmit}>
        <FormControl>
          <FormControl.Label>Why? <span className="optional">Optional</span></FormControl.Label>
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
          <RadioGroup.Label>Confidence <span className="optional">Optional</span></RadioGroup.Label>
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

        <div className="reflection-actions">
          <Button type="submit" variant="primary" size="large" loading={submitting}>
            Continue to reveal
          </Button>
          <Button type="button" size="large" disabled={submitting} onClick={() => void continueToReveal(true)}>
            Skip both <KeybindingHint keys="Escape" />
          </Button>
        </div>
        <p className="form-status" role="status">{status}</p>
      </form>
    </main>
  )
}
