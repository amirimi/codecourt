import {useEffect, useRef, useState} from 'react'
import {PageHeader, PageLayout, Stack} from '@primer/react'
import {useLocation, useNavigate, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {ReflectionPanel} from '../components/ReflectionPanel'
import {ReviewRail, decisions} from '../components/ReviewRail'
import {ScopeNote} from '../components/ScopeNote'
import type {CitedLine, ContextCard, Decision, ItemResponse} from '../types'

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
  const [reflection, setReflection] = useState<{judgmentId: string; revealUrl: string; label: string} | null>(null)
  const [confidence, setConfidence] = useState<number | null>(null)

  useEffect(() => {
    startedAt.current = performance.now()
    setElapsed(0)
    setOpenedContexts(new Set())
    setContexts({})
    setReflection(null)
    setConfidence(null)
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
      const response = await requestJson<{judgment_id: string; reveal_url: string}>(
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
      setSubmitting(false)
      setStatus('')
      setReflection({
        judgmentId: response.judgment_id,
        revealUrl: response.reveal_url,
        label: decisions.find((choice) => choice.value === decision)!.label,
      })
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
      if (event.altKey || event.ctrlKey || event.metaKey) return
      const typing =
        event.target instanceof HTMLInputElement ||
        event.target instanceof HTMLTextAreaElement ||
        event.target instanceof HTMLSelectElement
      if (reflection) {
        if (event.key === 'Escape') {
          event.preventDefault()
          void skipReflection()
          return
        }
        if (typing) return
        const level = Number(event.key)
        if (level >= 1 && level <= 3) {
          event.preventDefault()
          setConfidence(level)
        }
        return
      }
      if (typing) return
      const choice = decisions[Number(event.key) - 1]
      if (!choice) return
      event.preventDefault()
      void submitDecision(choice.value)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  async function skipReflection() {
    if (!reflection) return
    try {
      const response = await requestJson<{reveal_url: string}>(
        `/api/judgments/${reflection.judgmentId}/reflection${location.search}`,
        {method: 'POST', body: JSON.stringify({reason: null, confidence: null})},
      )
      navigate(response.reveal_url)
    } catch {
      navigate(reflection.revealUrl)
    }
  }

  if (loading) return <Loading label="Loading the review" />
  if (error || !data) return <Failure error={error ?? new Error('This review is unavailable.')} />
  const {item, judgment} = data

  return (
    <PageLayout
      containerWidth="full"
      padding="normal"
      rowGap="normal"
      columnGap="normal"
      className="register-tool pane-sticky"
    >
      <PageLayout.Header divider="line">
        <PageHeader>
          <PageHeader.TitleArea variant="large">
            <PageHeader.Title as="h1">{item.title}</PageHeader.Title>
          </PageHeader.TitleArea>
          <PageHeader.Description>
            <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
              <span>{item.repository}</span>
              <span className="rail-muted">·</span>
              <span className="rail-muted">
                {item.file_count} {item.file_count === 1 ? 'file' : 'files'} changed
              </span>
              <span className="rail-muted">·</span>
              <span className="rail-muted">{item.language}</span>
              <ScopeNote scope={data.scope} />
            </Stack>
          </PageHeader.Description>
        </PageHeader>
      </PageLayout.Header>

      <PageLayout.Content width="full">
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
      </PageLayout.Content>

      <PageLayout.Pane
        position="end"
        width="large"
        sticky
        offsetHeader="var(--header-height)"
        divider="line"
        aria-label="Review this change"
      >
        <ReviewRail
          item={item}
          elapsed={formatElapsed(elapsed)}
          locked={Boolean(judgment)}
          submitting={submitting}
          status={status}
          showShortcutHint={data.show_shortcut_hint}
          reflection={
            reflection && (
              <ReflectionPanel
                judgmentId={reflection.judgmentId}
                decisionLabel={reflection.label}
                search={location.search}
                confidence={confidence}
                onConfidenceChange={setConfidence}
                onSaved={(revealUrl) => navigate(revealUrl)}
              />
            )
          }
          citedLines={selectedLines}
          contextCards={item.context_cards}
          openedContexts={contexts}
          onDecide={(decision) => void submitDecision(decision)}
          onCitedLinesChange={setSelectedLines}
          onToggleContext={(key) => void toggleContext(key)}
          onReturnToReveal={() => navigate(data.reveal_url)}
        />
      </PageLayout.Pane>
    </PageLayout>
  )
}
