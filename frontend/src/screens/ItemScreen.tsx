import {useEffect, useRef, useState} from 'react'
import {Banner, Button, Label, Stack} from '@primer/react'
import {ChevronDownIcon, ChevronUpIcon, LockIcon} from '@primer/octicons-react'
import {KeybindingHint} from '@primer/react/experimental'
import {useLocation, useNavigate, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {ScopeNote} from '../components/ScopeNote'
import type {CitedLine, ContextCard, Decision, ItemResponse} from '../types'

const decisions: Array<{value: Decision; label: string; key: string}> = [
  {value: 'merge', label: 'Merge', key: '1'},
  {value: 'request_changes', label: 'Request changes', key: '2'},
  {value: 'need_context', label: 'Need more context', key: '3'},
]

function formatElapsed(milliseconds: number) {
  const seconds = Math.floor(milliseconds / 1000)
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

export function ItemScreen() {
  const {slug = ''} = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const requestUrl = `/api/items/${slug}${location.search}`
  const {data, error, loading} = useApi<ItemResponse>(requestUrl)
  const startedAt = useRef(performance.now())
  const [elapsed, setElapsed] = useState(0)
  const [selectedLines, setSelectedLines] = useState<CitedLine[]>([])
  const [openedContexts, setOpenedContexts] = useState<Set<string>>(new Set())
  const [contexts, setContexts] = useState<Record<string, ContextCard | 'loading'>>({})
  const [submitting, setSubmitting] = useState(false)
  const [status, setStatus] = useState('')

  useEffect(() => {
    startedAt.current = performance.now()
    setElapsed(0)
    setOpenedContexts(new Set())
    setContexts({})
    const interval = window.setInterval(() => setElapsed(performance.now() - startedAt.current), 1000)
    return () => window.clearInterval(interval)
  }, [slug])

  useEffect(() => {
    if (data?.judgment) setSelectedLines(data.judgment.selected_lines)
    else setSelectedLines([])
  }, [data])

  async function toggleContext(key: string) {
    if (data?.judgment) return
    if (contexts[key] && contexts[key] !== 'loading') {
      setContexts((current) => {
        const next = {...current}
        delete next[key]
        return next
      })
      return
    }
    setOpenedContexts((current) => new Set(current).add(key))
    setContexts((current) => ({...current, [key]: 'loading'}))
    try {
      const card = await requestJson<ContextCard>(`/api/items/${slug}/context/${key}`)
      setContexts((current) => ({...current, [key]: card}))
    } catch (caught) {
      setContexts((current) => {
        const next = {...current}
        delete next[key]
        return next
      })
      setStatus(caught instanceof Error ? caught.message : 'Context could not be loaded.')
    }
  }

  async function submitDecision(decision: Decision) {
    if (!data || data.judgment || submitting) return
    setSubmitting(true)
    setStatus('Saving your locked judgment…')
    try {
      const response = await requestJson<{judgment_id: string; next_url: string}>(
        `/api/items/${slug}/judgments${location.search}`,
        {
          method: 'POST',
          body: JSON.stringify({
            decision,
            time_to_judgment_ms: Math.round(performance.now() - startedAt.current),
            opened_contexts: [...openedContexts],
            selected_lines: selectedLines,
          }),
        },
      )
      navigate(response.next_url)
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) {
        const payload = caught.payload as {reveal_url?: string}
        if (payload.reveal_url) {
          navigate(payload.reveal_url)
          return
        }
      }
      setSubmitting(false)
      setStatus(caught instanceof Error ? caught.message : 'The judgment could not be saved.')
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey || event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLSelectElement) return
      const choice = decisions[Number(event.key) - 1]
      if (!choice) return
      event.preventDefault()
      void submitDecision(choice.value)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Loading the review" />
  if (error || !data) return <Failure error={error ?? new Error('This review is unavailable.')} />
  const {item, judgment} = data

  return (
    <main className="tool-page review-page">
      <header className="review-heading">
        <div>
          <p className="review-repository">{item.repository} <span>/</span> proposed change</p>
          <h1>{item.title}</h1>
          <p>{item.purpose}</p>
        </div>
        <Stack direction="horizontal" align="center" gap="condensed">
          <Label variant="secondary">{item.tier}</Label>
          <span className="review-timer" aria-label={`Elapsed review time ${formatElapsed(elapsed)}`}>
            {formatElapsed(elapsed)}
          </span>
        </Stack>
      </header>

      {judgment && (
        <Banner
          variant="info"
          title="Your judgment is locked."
          leadingVisual={<LockIcon />}
          primaryAction={<Banner.PrimaryAction onClick={() => navigate(data.reveal_url)}>Return to the reveal</Banner.PrimaryAction>}
        />
      )}
      <ScopeNote scope={data.scope} />

      <DiffView
        patch={item.patch}
        language={item.language}
        repository={item.repository}
        additions={item.additions}
        deletions={item.deletions}
        fileCount={item.file_count}
        citationEnabled
        locked={Boolean(judgment)}
        selectedLines={selectedLines}
        onSelectedLinesChange={setSelectedLines}
      />

      <section className="context-section" aria-labelledby="context-heading">
        <header>
          <h2 id="context-heading">Optional context</h2>
          <span>Other artifacts · not required to make your call</span>
        </header>
        <div className="context-list">
          {item.context_cards.map((meta) => {
            const card = contexts[meta.key]
            const expanded = Boolean(card)
            return (
              <article className="context-item" key={meta.key}>
                <Button
                  variant="invisible"
                  block
                  alignContent="start"
                  trailingVisual={expanded ? ChevronUpIcon : ChevronDownIcon}
                  aria-expanded={expanded}
                  disabled={Boolean(judgment)}
                  onClick={() => void toggleContext(meta.key)}
                >
                  {meta.label}
                </Button>
                {card === 'loading' && <p className="context-content">Loading…</p>}
                {card && card !== 'loading' && <p className="context-content">{card.content}</p>}
              </article>
            )
          })}
        </div>
      </section>

      {!judgment && (
        <section className="decision-dock" aria-labelledby="decision-heading">
          <div>
            <p className="eyebrow">YOUR REVIEW</p>
            <h2 id="decision-heading">What would you do?</h2>
          </div>
          <div className="decision-actions">
            {decisions.map((choice) => (
              <Button
                key={choice.value}
                size="large"
                block
                disabled={submitting}
                onClick={() => void submitDecision(choice.value)}
              >
                <KeybindingHint keys={choice.key} /> {choice.label}
              </Button>
            ))}
          </div>
          {data.show_shortcut_hint && <p className="shortcut-hint">Keyboard: 1 / 2 / 3 makes the call.</p>}
          <p className="form-status" role="status">{status}</p>
        </section>
      )}
    </main>
  )
}
