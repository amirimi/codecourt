import {useEffect, useRef, useState} from 'react'
import {PageHeader, PageLayout, Stack} from '@primer/react'
import {useLocation, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {OutcomePanel} from '../components/OutcomePanel'
import {CHANGE_VIEW, PracticeViews} from '../components/PracticeViews'
import {ReviewRail, decisions, type Answer} from '../components/ReviewRail'
import {ScopeNote} from '../components/ScopeNote'
import {SignInDialog} from '../components/account/SignInDialog'
import {useIdentity} from '../identity/IdentityProvider'
import {recordStep} from '../interactions'
import {useNarrow} from '../investigation/useNarrow'
import {jumpTo, lineAnchor} from '../jump'
import {clearPrepared, loadPrepared, savePrepared} from '../practice/preparedAnswer'
import type {CitedLine, ContextCard, ItemResponse} from '../types'

const EMPTY_ANSWER: Answer = {decision: null, reason: '', confidence: null}
const OUTCOME_PANE = {min: '320px', default: '512px', max: '640px'} as const

function formatElapsed(milliseconds: number) {
  const seconds = Math.floor(milliseconds / 1000)
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

function typingInto(target: EventTarget | null) {
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  )
}

function contextNote(judged: boolean) {
  if (judged) return 'Context stays readable after your answer. Opening it now is not recorded.'
  return 'Opening context is recorded with your answer. It is never penalised.'
}

export function ItemScreen() {
  const {slug = ''} = useParams()
  const location = useLocation()
  const {me} = useIdentity()
  const guest = me.owner.kind === 'guest'
  const narrow = useNarrow()
  const {data, error, loading, refresh} = useApi<ItemResponse>(`/api/items/${slug}${location.search}`)
  const startedAt = useRef(performance.now())
  const restoredFor = useRef<string | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [answer, setAnswer] = useState<Answer>(EMPTY_ANSWER)
  const [selectedLines, setSelectedLines] = useState<CitedLine[]>([])
  const [openedContexts, setOpenedContexts] = useState<string[]>([])
  const [openedFindings, setOpenedFindings] = useState<Set<string>>(new Set())
  const [contexts, setContexts] = useState<Record<string, ContextCard | 'loading'>>({})
  const [submitting, setSubmitting] = useState(false)
  const [signingIn, setSigningIn] = useState(false)
  const [status, setStatus] = useState('')
  const [view, setView] = useState(CHANGE_VIEW)
  const judgment = data?.judgment ?? null

  useEffect(() => {
    startedAt.current = performance.now()
    restoredFor.current = null
    setElapsed(0)
    setAnswer(EMPTY_ANSWER)
    setSelectedLines([])
    setOpenedContexts([])
    setOpenedFindings(new Set())
    setContexts({})
    setStatus('')
    setView(CHANGE_VIEW)
    const interval = window.setInterval(() => setElapsed(performance.now() - startedAt.current), 1000)
    return () => window.clearInterval(interval)
  }, [slug])

  useEffect(() => {
    if (!data || restoredFor.current === slug) return
    restoredFor.current = slug
    recordStep('case_opened', slug)
    if (data.judgment) {
      clearPrepared(slug)
      return
    }
    const prepared = loadPrepared(slug)
    if (!prepared) return
    startedAt.current = performance.now() - prepared.elapsedMs
    setElapsed(prepared.elapsedMs)
    setAnswer({decision: prepared.decision, reason: prepared.reason, confidence: prepared.confidence})
    setSelectedLines(prepared.selectedLines)
    setOpenedContexts(prepared.openedContexts)
  }, [data, slug])

  function prepare() {
    savePrepared(slug, {
      ...answer,
      selectedLines,
      openedContexts,
      elapsedMs: Math.round(performance.now() - startedAt.current),
    })
  }

  useEffect(() => {
    if (!data || judgment || restoredFor.current !== slug) return
    prepare()
  }, [answer, selectedLines, openedContexts])

  function toggleFinding(key: string) {
    setOpenedFindings((current) => {
      const next = new Set(current)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  async function openContext(key: string) {
    setView(key)
    if (key === CHANGE_VIEW || contexts[key]) return
    if (!judgment) setOpenedContexts((current) => (current.includes(key) ? current : [...current, key]))
    recordStep('context_opened', slug, {context: key})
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

  function showLine(line: CitedLine) {
    jumpTo(setView, CHANGE_VIEW, lineAnchor(line.path, line.side, line.line), true)
  }

  async function submit() {
    if (!data || judgment || submitting || answer.decision === null) return
    if (guest) {
      prepare()
      recordStep('sign_in_prompted', slug)
      setSigningIn(true)
      return
    }
    setSubmitting(true)
    setStatus('Submitting your answer…')
    const reason = answer.reason.trim()
    try {
      await requestJson<{judgment_id: string; outcome_url: string}>(`/api/items/${slug}/judgments${location.search}`, {
        method: 'POST',
        body: JSON.stringify({
          decision: answer.decision,
          reason: reason || null,
          confidence: answer.confidence,
          time_to_judgment_ms: Math.round(performance.now() - startedAt.current),
          findings_read: openedFindings.size > 0,
          opened_contexts: openedContexts,
          selected_lines: selectedLines,
        }),
      })
      clearPrepared(slug)
      setStatus('')
      await refresh()
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) {
        clearPrepared(slug)
        setStatus('')
        await refresh()
      } else {
        setStatus(caught instanceof Error ? caught.message : 'Your answer could not be submitted.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (judgment) return
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault()
        void submit()
        return
      }
      if (event.altKey || event.ctrlKey || event.metaKey || typingInto(event.target)) return
      const choice = decisions[Number(event.key) - 1]
      if (!choice) return
      event.preventDefault()
      setAnswer((current) => ({...current, decision: choice.value}))
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Loading the review" />
  if (error || !data) return <Failure error={error ?? new Error('This review is unavailable.')} />
  const {item} = data
  let paneWidth: 'large' | typeof OUTCOME_PANE = 'large'
  if (judgment && !narrow) paneWidth = OUTCOME_PANE
  let citedLines = selectedLines
  if (judgment) citedLines = judgment.selected_lines

  return (
    <PageLayout
      containerWidth="full"
      padding="none"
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
            <Stack gap="none">
              <span className="mono">
                {item.repository} / proposed change
                {item.version_context ? ` · ${item.version_context}` : ''}
              </span>
              <span className="note measure">{item.purpose}</span>
              <ScopeNote scope={data.scope} />
            </Stack>
          </PageHeader.Description>
        </PageHeader>
      </PageLayout.Header>

      <PageLayout.Content width="full">
        <PracticeViews
          item={item}
          view={view}
          contexts={contexts}
          onViewChange={(key) => void openContext(key)}
          note={contextNote(Boolean(judgment))}
          diff={
            <DiffView
              patch={item.patch}
              language={item.language}
              repository={item.repository}
              additions={item.additions}
              deletions={item.deletions}
              fileCount={item.file_count}
              citationEnabled
              locked={Boolean(judgment)}
              selectedLines={citedLines}
              onSelectedLinesChange={setSelectedLines}
            />
          }
        />
      </PageLayout.Content>

      <PageLayout.Pane
        position="end"
        width={paneWidth}
        sticky
        offsetHeader="var(--header-height)"
        divider="line"
        aria-label="Review this change"
      >
        <ReviewRail
          item={item}
          elapsed={formatElapsed(elapsed)}
          judgment={judgment}
          answer={answer}
          confidenceLabels={data.confidence_labels}
          guest={guest}
          submitting={submitting}
          status={status}
          showShortcutHint={data.show_shortcut_hint}
          citedLines={citedLines}
          openedFindings={openedFindings}
          outcome={judgment && <OutcomePanel slug={slug} search={location.search} />}
          onAnswerChange={setAnswer}
          onSubmit={() => void submit()}
          onOpenFinding={toggleFinding}
          onCitedLinesChange={setSelectedLines}
          onShowLine={showLine}
        />
      </PageLayout.Pane>
      {signingIn && <SignInDialog onClose={() => setSigningIn(false)} />}
    </PageLayout>
  )
}
