import {useEffect, useState} from 'react'
import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon, CheckIcon, CopyIcon} from '@primer/octicons-react'
import {useLocation, useNavigate, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {ScopeNote} from '../components/ScopeNote'
import type {CarryOutcome, CarryResponse} from '../types'

const outcomeOrder: CarryOutcome[] = ['found', 'looked_nothing', 'not_now']

function CommandBlock({command}: {command: string}) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(command)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false)
    }
  }

  return (
    <Stack gap="condensed">
      <pre className="cmd">{command}</pre>
      <Stack direction="horizontal" justify="space-between" align="center" gap="condensed" wrap="wrap">
        <p className="note">Nothing leaves your machine. This is a grep, not an upload.</p>
        <Button size="small" leadingVisual={copied ? CheckIcon : CopyIcon} onClick={() => void copy()}>
          {copied ? 'Copied' : 'Copy'}
        </Button>
      </Stack>
    </Stack>
  )
}

export function CarryScreen() {
  const {slug = ''} = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const {data, error, loading} = useApi<CarryResponse>(`/api/items/${slug}/carry${location.search}`)
  const [outcome, setOutcome] = useState<CarryOutcome | null>(null)
  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState('')

  useEffect(() => {
    setOutcome(data?.carry?.outcome ?? null)
  }, [data])

  useEffect(() => {
    if (!(error instanceof ApiError) || error.status !== 409) return
    const detail = (error.payload as {detail?: {item_url?: string}}).detail
    if (detail?.item_url) navigate(detail.item_url, {replace: true})
  }, [error, navigate])

  async function record(choice: CarryOutcome) {
    if (saving) return
    setSaving(true)
    setStatus('Recording the outcome…')
    try {
      await requestJson<{outcome: CarryOutcome}>(`/api/items/${slug}/carry${location.search}`, {
        method: 'POST',
        body: JSON.stringify({outcome: choice}),
      })
      setOutcome(choice)
      setStatus('')
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'The outcome could not be recorded.')
    } finally {
      setSaving(false)
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Enter' || event.altKey || event.ctrlKey || event.metaKey) return
      if (event.target instanceof HTMLButtonElement || event.target instanceof HTMLAnchorElement) return
      event.preventDefault()
      if (data) navigate(data.next_url)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Opening the motif" />
  if (error || !data) return <Failure error={error ?? new Error('This carry is unavailable.')} />
  const {motif} = data

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <ScopeNote scope={data.scope} />
          <p className="eyebrow">Carry it</p>
          <h1 className="display display-hero">
            You have this pattern too.
            <br />
            It takes about a minute to find out.
          </h1>
          <p className="lede">
            {data.item.repository} is not your problem. The motif is. Here is where it lives in code you
            actually own.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">The move</p>
              <p className="lede">{motif.move}</p>
              <p className="note">{motif.move_note}</p>
            </Stack>
          </div>

          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">Somewhere to start</p>
              <CommandBlock command={motif.command} />
            </Stack>
          </div>

          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">What you are looking for</p>
              <table className="tbl">
                <tbody>
                  {motif.hits.map((hit) => (
                    <tr key={hit.pattern}>
                      <td>{hit.pattern}</td>
                      <td>{hit.weight}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Stack>
          </div>

          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">Did you find one?</p>
              <Stack direction="horizontal" gap="condensed" wrap="wrap">
                {outcomeOrder.map((choice) => (
                  <Button
                    key={choice}
                    variant={outcome === choice ? 'primary' : 'default'}
                    disabled={saving}
                    aria-pressed={outcome === choice}
                    onClick={() => void record(choice)}
                  >
                    {data.outcome_labels[choice]}
                  </Button>
                ))}
              </Stack>
              <p className="note">
                Only the count is recorded, never what you found or where. This is the one number that
                tells you whether any of this is working.
              </p>
              <p className="form-status" role="status">
                {status}
              </p>
            </Stack>
          </div>

          {data.pending_change && (
            <div className="quiet">
              <Stack gap="condensed">
                <p className="eyebrow">The same move on a pending change</p>
                <p className="note">
                  {data.pending_change.title}. {data.pending_change.provenance_label}, with no outcome to reveal. Predict,
                  run a real check, and keep the evidence.{' '}
                  <InternalLink to={data.pending_change.url}>Investigate →</InternalLink>
                </p>
              </Stack>
            </div>
          )}

          <hr className="rule" />

          <Stack direction="horizontal" justify="space-between" align="center" gap="normal" wrap="wrap">
            <p className="mono">
              {data.next_item
                ? `${data.next_item.repository} is next`
                : 'that is every change in this set'}
            </p>
            <Button
              id="next-item"
              variant={outcome ? 'primary' : 'default'}
              trailingVisual={ArrowRightIcon}
              onClick={() => navigate(data.next_url)}
            >
              {data.next_item ? 'Next change' : 'Widen the set'}
            </Button>
          </Stack>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
