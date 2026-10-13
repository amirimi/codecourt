import {useEffect, useRef, useState} from 'react'
import {Stack} from '@primer/react'
import {useParams} from 'react-router-dom'
import {requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {CaseIntro} from '../components/CaseIntro'
import {DiffView} from '../components/DiffView'
import {InternalLink} from '../components/InternalLink'
import {ReviewWorkspace} from '../components/ReviewWorkspace'
import {ViewTabs} from '../components/ViewTabs'
import {SignInDialog} from '../components/account/SignInDialog'
import {SourceView} from '../components/investigation/SourceView'
import {InlineCode} from '../components/track/InlineCode'
import {ChosenAnswer, TrackAnswer} from '../components/track/TrackAnswer'
import {TrackResult} from '../components/track/TrackResult'
import {useDiffLayout} from '../diffLayout'
import {useSubmitFocus} from '../focus'
import {typingInto} from '../keys'
import {useIdentity} from '../identity/IdentityProvider'
import {trackEvent} from '../analytics'
import {recordStep} from '../interactions'
import {jumpTo, lineAnchor} from '../jump'
import {clearPreparedTrack, loadPreparedTrack, savePreparedTrack} from '../practice/preparedAnswer'
import type {CitedLine, TrackAttempt, TrackCaseResponse, TrackProgress} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

const CHANGE_VIEW = 'change'

interface Pending {
  id: string
  answer: string
}

function stateOf(progress: TrackProgress, caseKey: string) {
  return progress.steps.find((step) => step.key === caseKey)?.state
}

function errorMessage(caught: unknown, fallback: string) {
  if (caught instanceof Error) return caught.message
  return fallback
}

export function TrackCaseScreen() {
  const {trackKey = '', caseKey = ''} = useParams()
  const {me} = useIdentity()
  const guest = me.owner.kind === 'guest'
  const diffLayout = useDiffLayout()
  const {data, error, loading, setData} = useApi<TrackCaseResponse>(`/api/tracks/${trackKey}/cases/${caseKey}`)
  let title: string | null = null
  if (data) title = titled(data.case.question)
  useDocumentTitle(title)
  const startedAt = useRef(performance.now())
  const restoredFor = useRef<string | null>(null)
  const pending = useRef<Pending | null>(null)
  const seenFor = useRef<string | null>(null)
  const [chosen, setChosen] = useState<string | null>(null)
  const [hintOpen, setHintOpen] = useState(false)
  const [openedViews, setOpenedViews] = useState<string[]>([])
  const [view, setView] = useState(CHANGE_VIEW)
  const [retrying, setRetrying] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [signingIn, setSigningIn] = useState(false)
  const [status, setStatus] = useState('')
  const [arriving, setArriving] = useState<string | null>(null)
  const latest = data?.latest ?? null
  const answering = latest === null || retrying
  const [focusSubmit, setFocusSubmit] = useSubmitFocus(guest, chosen !== null)

  useEffect(() => {
    startedAt.current = performance.now()
    restoredFor.current = null
    pending.current = null
    seenFor.current = null
    setChosen(null)
    setHintOpen(false)
    setOpenedViews([])
    setView(CHANGE_VIEW)
    setRetrying(false)
    setStatus('')
    setArriving(null)
    setFocusSubmit(false)
  }, [caseKey])

  useEffect(() => {
    if (!data || restoredFor.current === caseKey) return
    restoredFor.current = caseKey
    recordStep('track_case_opened', caseKey, {track: trackKey})
    if (data.latest) {
      clearPreparedTrack(caseKey)
      return
    }
    const prepared = loadPreparedTrack(caseKey)
    if (!prepared) return
    startedAt.current = performance.now() - prepared.elapsedMs
    setChosen(prepared.answer)
    setHintOpen(prepared.hintOpen)
    setOpenedViews(prepared.openedViews)
    setFocusSubmit(prepared.answer !== null)
  }, [data, caseKey])

  useEffect(() => {
    if (!data || !answering || restoredFor.current !== caseKey) return
    savePreparedTrack(caseKey, {
      answer: chosen,
      hintOpen,
      openedViews,
      elapsedMs: Math.round(performance.now() - startedAt.current),
    })
  }, [chosen, hintOpen, openedViews])

  useEffect(() => {
    if (!data || !latest || latest.id === null || latest.seen || retrying) return
    if (seenFor.current === latest.id) return
    const attemptId = latest.id
    seenFor.current = attemptId
    const wasDone = stateOf(data.progress, caseKey) === 'done'
    requestJson<{progress: TrackProgress}>(`/api/tracks/${trackKey}/attempts/${attemptId}/seen`, {method: 'POST'})
      .then((response) => {
        setData({...data, latest: {...latest, seen: true}, progress: response.progress})
        if (!wasDone) setArriving(caseKey)
        if (response.progress.finished && !data.progress.finished) trackEvent({name: 'track-finished', track: trackKey})
      })
      .catch(() => {
        seenFor.current = null
      })
  }, [data, latest, retrying])

  function choose(key: string) {
    if (chosen === key) return
    setChosen(key)
    recordStep('track_answer_chosen', caseKey, {track: trackKey, answer: key})
  }

  function openHint() {
    setHintOpen(true)
    recordStep('track_hint_opened', caseKey, {track: trackKey})
  }

  function openView(key: string) {
    setView(key)
    if (key === CHANGE_VIEW || openedViews.includes(key)) return
    if (answering) setOpenedViews((current) => [...current, key])
    recordStep('track_view_opened', caseKey, {track: trackKey, view: key})
  }

  function showLine(line: CitedLine) {
    jumpTo(setView, CHANGE_VIEW, lineAnchor(line.path, line.side, line.line), true)
  }

  function retry() {
    startedAt.current = performance.now()
    pending.current = null
    setRetrying(true)
    setChosen(null)
    setHintOpen(false)
    setOpenedViews([])
    setArriving(null)
    setStatus('')
  }

  function submissionId(answer: string) {
    if (pending.current?.answer === answer) return pending.current.id
    const next = {id: crypto.randomUUID(), answer}
    pending.current = next
    return next.id
  }

  async function submit() {
    if (!data || !answering || submitting || chosen === null) return
    if (guest) {
      recordStep('sign_in_prompted', caseKey)
      setSigningIn(true)
      return
    }
    setSubmitting(true)
    setStatus('Submitting your answer…')
    try {
      const response = await requestJson<{attempt: TrackAttempt}>(`/api/tracks/${trackKey}/cases/${caseKey}/attempts`, {
        method: 'POST',
        body: JSON.stringify({
          attempt_id: submissionId(chosen),
          answer: chosen,
          hint_open: hintOpen,
          opened_views: openedViews,
          elapsed_ms: Math.round(performance.now() - startedAt.current),
        }),
      })
      pending.current = null
      clearPreparedTrack(caseKey)
      setStatus('')
      setRetrying(false)
      setData({...data, latest: response.attempt})
      trackEvent({name: 'answer', kind: 'track'})
    } catch (caught) {
      setStatus(errorMessage(caught, 'Your answer could not be submitted. Try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!data || !answering) return
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault()
        void submit()
        return
      }
      if (event.altKey || event.ctrlKey || event.metaKey || typingInto(event.target)) return
      const answer = data.case.answers[Number(event.key) - 1]
      if (!answer) return
      event.preventDefault()
      choose(answer.key)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Loading the case" />
  if (error || !data) return <Failure error={error ?? new Error('This case is unavailable.')} />
  const {track, case: trackCase, progress} = data
  let citedLines: CitedLine[] = []
  if (!answering && latest) citedLines = latest.cites

  return (
    <ReviewWorkspace
      layout={diffLayout.layout}
      railLabel="Answer this case"
      className="track-workspace"
      header={
        <Stack gap="condensed">
          <p className="track-breadcrumb">
            <InternalLink to={track.url}>{track.title}</InternalLink>
          </p>
          <CaseIntro
            introduction={trackCase.introduction}
            level="h1"
            ask={
              <h2 className="track-question" id="track-question">
                <InlineCode text={trackCase.question} />
              </h2>
            }
          />
        </Stack>
      }
      code={
        <ViewTabs
          label="Change and context"
          idPrefix="track"
          active={view}
          onChange={openView}
          shortcuts
          tabs={[
            {
              key: CHANGE_VIEW,
              label: 'Change',
              content: (
                <DiffView
                  patch={trackCase.patch}
                  language={trackCase.language}
                  repository={trackCase.repository}
                  additions={trackCase.additions}
                  deletions={trackCase.deletions}
                  fileCount={trackCase.file_count}
                  locked
                  selectedLines={citedLines}
                  diffLayout={diffLayout}
                />
              ),
            },
            ...trackCase.views.map((source) => ({
              key: source.key,
              label: source.label,
              content: <SourceView source={source.source} language={source.language} label={source.path} />,
            })),
          ]}
        />
      }
      rail={
        <>
          {answering && (
            <TrackAnswer
              trackCase={trackCase}
              total={progress.total}
              chosen={chosen}
              hintOpen={hintOpen}
              guest={guest}
              submitting={submitting}
              focusSubmit={focusSubmit}
              status={status}
              onChoose={choose}
              onOpenHint={openHint}
              onSubmit={() => void submit()}
            />
          )}
          {!answering && latest && (
            <TrackResult
              track={track}
              trackCase={trackCase}
              attempt={latest}
              progress={progress}
              arriving={arriving}
              onRetry={retry}
              onShowLine={showLine}
            />
          )}
          {signingIn && (
            <SignInDialog
              answer={<ChosenAnswer trackCase={trackCase} chosen={chosen} />}
              onClose={() => setSigningIn(false)}
            />
          )}
        </>
      }
    />
  )
}
